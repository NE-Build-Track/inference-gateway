import { Dialog } from '../../shared/ui/Dialog.view.tsx'
import { Choice, Field } from '../../shared/ui/Field.view.tsx'
import { Form } from '../../shared/ui/Form.view.tsx'
import type { AddUserProps, Billing } from './users.types.ts'

export function AddUser({ busy, problem, onSubmit, onClose }: AddUserProps) {
  return (
    <Dialog title="Add a user" onClose={onClose}>
      <Form
        fields={['name', 'email', 'billing', 'currency']}
        submit="Add"
        busy={busy}
        problem={problem}
        onSubmit={(values) => onSubmit({ ...values, billing: values.billing as Billing })}
        onCancel={onClose}
      >
        <Field label="Name" name="name" maxLength={200} autoComplete="off" required />
        <Field
          label="Email address"
          name="email"
          type="email"
          optional
          maxLength={254}
          autoComplete="off"
          hint="Whoever reads mail there can sign in to the customer portal as this user."
        />
        <fieldset>
          <legend>Billing</legend>
          <Choice
            type="radio"
            name="billing"
            value="prepaid"
            label="Prepaid"
            hint="They can spend what is on their balance."
            defaultChecked
          />
          <Choice
            type="radio"
            name="billing"
            value="unlimited"
            label="Unlimited"
            hint="Their requests are recorded, and nothing stops them."
          />
        </fieldset>
        <Field
          label="Currency"
          name="currency"
          defaultValue="USD"
          pattern="[A-Za-z]{3}"
          title="Three letters, such as USD"
          autoComplete="off"
          hint="It must be the currency of your prices, and can't be changed later."
          required
        />
      </Form>
    </Dialog>
  )
}
