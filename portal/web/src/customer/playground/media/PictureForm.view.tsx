import { Area } from '../../../shared/ui/Area.view.tsx'
import { Field } from '../../../shared/ui/Field.view.tsx'
import { Form } from '../../../shared/ui/Form.view.tsx'
import { Select } from '../../../shared/ui/Select.view.tsx'
import type { PictureFormProps } from './media.types.ts'

const FIELDS = ['prompt', 'size', 'many'] as const
const FILES = ['image', 'mask'] as const

export function PictureForm({ given, words, sizes, ...props }: PictureFormProps) {
  return (
    <Form
      fields={FIELDS}
      files={FILES}
      submit={props.submit}
      busy={props.busy}
      problem={props.problem}
      onSubmit={(values, files) => props.onSubmit({ ...values, ...files })}
      onStop={props.onStop}
    >
      {given !== 'none' && (
        <Field
          type="file"
          label={given === 'one' ? 'Your picture' : 'Your picture, or several'}
          name="image"
          accept="image/png,image/jpeg,image/webp"
          multiple={given === 'several'}
          required
          hint="Up to 8 MB in all. PNG works with every model"
        />
      )}
      {given === 'several' && (
        <Field
          type="file"
          label="Mask"
          name="mask"
          accept="image/png"
          optional
          hint="A PNG of the same size, see-through where the picture may change"
        />
      )}
      {words && <Area label={words.label} name="prompt" required defaultValue={words.example} />}
      <div className="pair">
        <Select label="Size" name="size" value="" options={sizes} />
        <Field
          type="number"
          label="How many"
          name="many"
          min={1}
          max={10}
          required
          defaultValue={1}
        />
      </div>
    </Form>
  )
}
