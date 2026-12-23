import { Dialog } from '../../shared/ui/Dialog.view.tsx'
import { Choice, Field } from '../../shared/ui/Field.view.tsx'
import { Form } from '../../shared/ui/Form.view.tsx'
import type { CorrectionFormProps } from './requests.types.ts'

export function CorrectionForm({ draft, currency, onSubmit, onClose }: CorrectionFormProps) {
  return (
    <Dialog title="Correct the charge" onClose={onClose}>
      <Form
        fields={['way', 'amount', 'reason']}
        submit="Continue"
        busy={false}
        problem={null}
        onSubmit={onSubmit}
        onCancel={onClose}
      >
        <fieldset>
          <legend>What to do</legend>
          <Choice
            type="radio"
            name="way"
            value="back"
            label="Give money back"
            defaultChecked={draft.way === 'back'}
          />
          <Choice
            type="radio"
            name="way"
            value="more"
            label="Charge more"
            defaultChecked={draft.way === 'more'}
          />
        </fieldset>
        <Field
          label={`Amount in ${currency}`}
          name="amount"
          inputMode="decimal"
          pattern="(?=.*[1-9])\d{1,9}(\.\d{1,9})?"
          title="An amount such as 0.25, and not zero"
          autoComplete="off"
          defaultValue={draft.amount}
          required
        />
        <Field
          label="Reason"
          name="reason"
          maxLength={500}
          autoComplete="off"
          defaultValue={draft.reason}
          hint="The customer doesn't see it."
          required
        />
      </Form>
    </Dialog>
  )
}
