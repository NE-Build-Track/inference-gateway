import { Dialog } from '../../shared/ui/Dialog.view.tsx'
import { Choice, Field } from '../../shared/ui/Field.view.tsx'
import { Form } from '../../shared/ui/Form.view.tsx'
import type { PriceField, PriceFormProps, Unit } from './prices.types.ts'

const FIELDS: PriceField[] = [
  'model',
  'currency',
  'input',
  'cached',
  'output',
  'rate',
  'hold',
  'version',
]
const UNITS: { unit: Unit; label: string; rate: string }[] = [
  { unit: 'token', label: 'Tokens', rate: '' },
  { unit: 'minute', label: 'Minutes of voice or recording', rate: 'Per minute' },
  { unit: 'character', label: 'Characters spoken', rate: 'Per million characters' },
  { unit: 'image', label: 'Images', rate: 'Per image' },
]
const AMOUNT = {
  inputMode: 'decimal',
  pattern: String.raw`\d{1,9}(\.\d{1,9})?`,
  title: 'An amount such as 0.60 or 2',
  autoComplete: 'off',
} as const

export function PriceForm({ draft, models, onUnit, onSubmit, onClose }: PriceFormProps) {
  return (
    <Dialog title="Set a price" onClose={onClose}>
      <Form
        fields={FIELDS}
        submit="Continue"
        busy={false}
        problem={null}
        onSubmit={(values) => onSubmit({ ...values, unit: draft.unit })}
        onCancel={onClose}
      >
        <Field
          label="Model"
          name="model"
          list="models"
          maxLength={200}
          autoComplete="off"
          defaultValue={draft.model}
          hint="The name that customers use."
          required
        />
        <datalist id="models">
          {models.map((model) => (
            <option key={model} value={model} />
          ))}
        </datalist>
        <fieldset>
          <legend>Charge by</legend>
          {UNITS.map(({ unit, label }) => (
            <Choice
              key={unit}
              type="radio"
              name="unit"
              value={unit}
              label={label}
              checked={unit === draft.unit}
              onChange={() => onUnit(unit)}
            />
          ))}
        </fieldset>
        {draft.unit === 'token' ? (
          <>
            <Field
              label="Input, per million tokens"
              name="input"
              defaultValue={draft.input}
              {...AMOUNT}
              required
            />
            <Field
              label="Cached input, per million tokens"
              name="cached"
              defaultValue={draft.cached}
              {...AMOUNT}
              hint="Without one, cached input costs the same as other input."
              optional
            />
            <Field
              label="Output, per million tokens"
              name="output"
              defaultValue={draft.output}
              {...AMOUNT}
              required
            />
          </>
        ) : (
          <Field
            label={UNITS.find(({ unit }) => unit === draft.unit)?.rate ?? ''}
            name="rate"
            defaultValue={draft.rate}
            {...AMOUNT}
            required
          />
        )}
        {(draft.unit === 'token' || draft.unit === 'minute') && (
          <Field
            label="Held while a request runs"
            name="hold"
            defaultValue={draft.hold}
            {...AMOUNT}
            hint="A prepaid request needs this much on the balance to start. 0.05 unless you give another."
            optional
          />
        )}
        <Field
          label="Currency"
          name="currency"
          defaultValue={draft.currency}
          pattern="[A-Za-z]{3}"
          title="Three letters, such as USD"
          autoComplete="off"
          hint="A prepaid user can only pay in the currency of their balance."
          required
        />
        <Field
          label="Name of this version"
          name="version"
          defaultValue={draft.version}
          pattern="[^\/]+"
          title="Anything without a slash"
          maxLength={200}
          autoComplete="off"
          hint="Each request keeps it, so that its price can be found again."
          required
        />
      </Form>
    </Dialog>
  )
}
