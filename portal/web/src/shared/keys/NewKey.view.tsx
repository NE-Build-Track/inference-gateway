import { Dialog } from '../ui/Dialog.view.tsx'
import { Choice, Field } from '../ui/Field.view.tsx'
import { Form } from '../ui/Form.view.tsx'
import type { NewKeyProps } from './keys.types.ts'

export function NewKey({ today, busy, problem, onSubmit, onClose }: NewKeyProps) {
  return (
    <Dialog title="Create a key" onClose={onClose}>
      <Form
        fields={['name', 'allows', 'until']}
        submit="Create"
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
          hint="Such as the app or the person that will use it."
          required
        />
        <fieldset>
          <legend>What it can do</legend>
          <Choice type="radio" name="allows" value="inference" label="Call models" defaultChecked />
          <Choice
            type="radio"
            name="allows"
            value="inference,reports"
            label="Call models, and read its owner's usage"
          />
          <Choice type="radio" name="allows" value="reports" label="Only read its owner's usage" />
        </fieldset>
        <Field
          label="Last day"
          name="until"
          type="date"
          optional
          min={today}
          hint="It stops working at the end of this day. Without one, it works until it is revoked."
        />
      </Form>
    </Dialog>
  )
}
