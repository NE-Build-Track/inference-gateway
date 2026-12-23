import { Dialog } from '../../../shared/ui/Dialog.view.tsx'
import { Field } from '../../../shared/ui/Field.view.tsx'
import { Form } from '../../../shared/ui/Form.view.tsx'
import type { CreditFormProps } from './credits.types.ts'

export function CreditForm({ draft, currency, onSubmit, onClose }: CreditFormProps) {
  return (
    <Dialog title="Add credit" onClose={onClose}>
      <Form
        fields={['amount', 'reason']}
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
          pattern="-?(?=.*[1-9])\d{1,9}(\.\d{1,9})?"
          title="An amount such as 20 or 2.50, and not zero"
          autoComplete="off"
          defaultValue={draft.amount}
          hint="Put a minus in front to take credit back."
          required
        />
        <Field
          label="Reason"
          name="reason"
          maxLength={500}
          autoComplete="off"
          defaultValue={draft.reason}
          hint="Such as an invoice number. The user doesn't see it."
          required
        />
      </Form>
    </Dialog>
  )
}
