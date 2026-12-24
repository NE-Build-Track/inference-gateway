import { Area } from '../../../shared/ui/Area.view.tsx'
import { Choice, Field } from '../../../shared/ui/Field.view.tsx'
import { Form } from '../../../shared/ui/Form.view.tsx'
import type { VoiceFormProps } from './voice.types.ts'

const FIELDS = ['instructions', 'voice', 'microphone'] as const

/** What a call starts with. */
export function VoiceForm({ last, ...props }: VoiceFormProps) {
  return (
    <Form
      fields={FIELDS}
      submit="Start the call"
      busy={props.busy}
      problem={props.problem}
      onSubmit={props.onSubmit}
    >
      <Area
        label="Instructions for the model"
        name="instructions"
        defaultValue={last?.instructions ?? 'Keep your answers short and friendly.'}
      />
      <Field
        label="Voice"
        name="voice"
        optional
        defaultValue={last?.voice}
        hint="Each model has voices of its own, and chooses one if you don't"
      />
      <Choice
        type="checkbox"
        label="Use the microphone"
        name="microphone"
        defaultChecked={last?.microphone ?? true}
        hint="Without it you can type, and hear the answers. Headphones keep the model from hearing itself"
      />
      <p className="hint">You pay for the time that the call is open, also while nobody speaks.</p>
    </Form>
  )
}
