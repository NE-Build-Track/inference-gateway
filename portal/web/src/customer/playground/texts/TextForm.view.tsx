import { Area } from '../../../shared/ui/Area.view.tsx'
import { Field } from '../../../shared/ui/Field.view.tsx'
import { Form } from '../../../shared/ui/Form.view.tsx'
import type { TextFormProps } from './texts.types.ts'

const FIELDS = ['text', 'most'] as const

export function TextForm(props: TextFormProps) {
  return (
    <Form
      fields={FIELDS}
      submit={props.submit}
      busy={props.busy}
      problem={props.problem}
      onSubmit={props.onSubmit}
      onStop={props.onStop}
    >
      <Area
        label={props.label}
        name="text"
        required
        defaultValue={props.example}
        {...(props.hint ? { hint: props.hint } : {})}
      />
      {props.limited && (
        <Field
          label="Longest answer, in tokens"
          name="most"
          type="number"
          min={1}
          required
          defaultValue={200}
        />
      )}
    </Form>
  )
}
