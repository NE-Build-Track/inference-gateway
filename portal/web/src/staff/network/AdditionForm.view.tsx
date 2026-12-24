import { Dialog } from '../../shared/ui/Dialog.view.tsx'
import { Field } from '../../shared/ui/Field.view.tsx'
import { Form } from '../../shared/ui/Form.view.tsx'
import type { AdditionFormProps } from './network.types.ts'

export function AdditionForm({ amount, currency, onSubmit, onClose }: AdditionFormProps) {
  return (
    <Dialog title="Add to the allowance" onClose={onClose}>
      <Form
        fields={['amount']}
        submit="Continue"
        busy={false}
        problem={null}
        onSubmit={onSubmit}
        onCancel={onClose}
      >
        <Field
          label={`Amount in ${currency}`}
          name="amount"
          inputMode="decimal"
          pattern="(?=.*[1-9])\d{1,9}(\.\d{1,6})?"
          title="An amount such as 20 or 2.50, and not zero"
          autoComplete="off"
          defaultValue={amount}
          hint="It comes out of the grant that pays for the gateway. You can't take it back here."
          required
        />
      </Form>
    </Dialog>
  )
}
