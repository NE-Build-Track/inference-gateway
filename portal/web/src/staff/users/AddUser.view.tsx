import { Dialog } from '../../shared/ui/Dialog.view.tsx'
import { Choice, Field } from '../../shared/ui/Field.view.tsx'
import { Form } from '../../shared/ui/Form.view.tsx'
import type { AddUserProps, Billing } from './users.types.ts'

export function AddUser({ draft, onSubmit, onClose }: AddUserProps) {
  return (
    <Dialog title="Add a user" onClose={onClose}>
      <Form
        fields={['name', 'email', 'billing', 'currency', 'credit', 'invite']}
        submit="Continue"
        busy={false}
        problem={null}
        onSubmit={({ billing, invite, ...values }) =>
          onSubmit({ ...values, billing: billing as Billing, invite: invite === 'yes' })
        }
        onCancel={onClose}
      >
        <Field
          label="Name"
          name="name"
          maxLength={200}
          autoComplete="off"
          defaultValue={draft.name}
          required
        />
        <Field
          label="Email address"
          name="email"
          type="email"
          optional
          maxLength={254}
          autoComplete="off"
          defaultValue={draft.email}
          hint="Whoever reads mail there can sign in to the customer portal as this user."
        />
        <Choice
          type="checkbox"
          name="invite"
          value="yes"
          label="Send an invitation"
          hint="An email to that address, with a link to the customer portal."
          defaultChecked={draft.invite}
        />
        <fieldset>
          <legend>Billing</legend>
          <Choice
            type="radio"
            name="billing"
            value="prepaid"
            label="Prepaid"
            hint="They can spend what is on their balance."
            defaultChecked={draft.billing === 'prepaid'}
          />
          <Choice
            type="radio"
            name="billing"
            value="unlimited"
            label="Unlimited"
            hint="Their requests are recorded, and nothing stops them."
            defaultChecked={draft.billing === 'unlimited'}
          />
        </fieldset>
        <Field
          label="Currency"
          name="currency"
          defaultValue={draft.currency}
          pattern="[A-Za-z]{3}"
          title="Three letters, such as USD"
          autoComplete="off"
          hint="It must be the currency of your prices, and can't be changed later."
          required
        />
        <Field
          label="First credit"
          name="credit"
          inputMode="decimal"
          optional
          pattern="(?=.*[1-9])\d{1,9}(\.\d{1,9})?"
          title="An amount such as 20 or 2.50"
          autoComplete="off"
          defaultValue={draft.credit}
          hint="An amount in that currency."
        />
      </Form>
    </Dialog>
  )
}
