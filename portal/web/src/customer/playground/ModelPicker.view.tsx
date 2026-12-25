import { Select } from '../../shared/ui/Select.view.tsx'

export type ModelPickerProps = {
  model: string
  models: readonly string[]
  price: string
  /** Null for a customer without a limit, or while it isn't known. */
  available: string | null
  onPick: (model: string) => void
}

/** Which model to use, what it costs, and what there is to spend. */
export function ModelPicker({ model, models, price, available, onPick }: ModelPickerProps) {
  return (
    <div className="picker">
      <Select
        key={model}
        label="Model"
        name="model"
        value={model}
        options={models.map((name) => ({ value: name, label: name }))}
        onChange={onPick}
      />
      <p className="hint">
        {price}.{available && ` You have ${available} to spend.`}
      </p>
    </div>
  )
}
