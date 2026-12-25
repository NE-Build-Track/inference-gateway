import { Area } from '../../../shared/ui/Area.view.tsx'
import { Field } from '../../../shared/ui/Field.view.tsx'
import { Form } from '../../../shared/ui/Form.view.tsx'
import { Select } from '../../../shared/ui/Select.view.tsx'
import type { SpeechFormProps } from './media.types.ts'

const FIELDS = ['text', 'voice', 'format', 'speed'] as const
/** Raw samples, `pcm`, are left out: a browser can't play them. */
const FORMATS = [
  { value: 'wav', label: 'WAV' },
  { value: 'mp3', label: 'MP3' },
  { value: 'opus', label: 'Opus' },
  { value: 'aac', label: 'AAC' },
  { value: 'flac', label: 'FLAC' },
]

export function SpeechForm(props: SpeechFormProps) {
  return (
    <Form
      fields={FIELDS}
      submit="Read it aloud"
      busy={props.busy}
      problem={props.problem}
      onSubmit={props.onSubmit}
      onStop={props.onStop}
    >
      <Area
        label="Text to read"
        name="text"
        required
        maxLength={4096}
        defaultValue="The ferry leaves at nine, at noon and at four."
      />
      <Field
        label="Voice"
        name="voice"
        required
        defaultValue="alloy"
        hint="Each model has voices of its own. Most know OpenAI's names, such as alloy and nova"
      />
      <div className="pair">
        <Select label="Format" name="format" value="wav" options={FORMATS} />
        <Field
          type="number"
          label="Speed"
          name="speed"
          min={0.25}
          max={4}
          step={0.25}
          optional
          hint="1 is normal, and 2 is twice as fast"
        />
      </div>
    </Form>
  )
}
