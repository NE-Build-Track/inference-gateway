import { Field } from '../../../shared/ui/Field.view.tsx'
import { Form } from '../../../shared/ui/Form.view.tsx'
import { Select } from '../../../shared/ui/Select.view.tsx'
import type { RecordingFormProps } from './media.types.ts'

const FIELDS = ['format', 'language', 'words'] as const
const FILES = ['recording'] as const
const FORMATS = [
  { value: 'json', label: 'Text' },
  { value: 'verbose_json', label: 'Text with times' },
  { value: 'srt', label: 'Subtitles, SRT' },
  { value: 'vtt', label: 'Subtitles, VTT' },
]

export function RecordingForm({ language, ...props }: RecordingFormProps) {
  return (
    <Form
      fields={FIELDS}
      files={FILES}
      submit="Write it down"
      busy={props.busy}
      problem={props.problem}
      onSubmit={(values, files) => props.onSubmit({ ...values, ...files })}
      onStop={props.onStop}
    >
      <Field
        type="file"
        label="Recording"
        name="recording"
        accept="audio/*,video/mp4,video/webm"
        required
        hint="Up to 8 MB, which is about 9 minutes of MP3"
      />
      <Select label="Write it as" name="format" value="json" options={FORMATS} />
      {language && (
        <Field
          label="Language"
          name="language"
          optional
          pattern="[a-z]{2,3}"
          hint="Two letters, such as en or fr. Without them, the model finds out by itself"
        />
      )}
      <Field
        label="Names and unusual words"
        name="words"
        optional
        hint="Helps the model to spell them"
      />
    </Form>
  )
}
