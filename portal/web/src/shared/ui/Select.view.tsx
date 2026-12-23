import { useId } from 'react'

export type SelectProps = {
  label: string
  name: string
  value: string
  options: readonly { value: string; label: string }[]
}

/** A labelled list to choose one thing from. */
export function Select({ label, name, value, options }: SelectProps) {
  const id = useId()
  return (
    <div className="field">
      <label htmlFor={id}>{label}</label>
      <select id={id} name={name} defaultValue={value}>
        {options.map((option) => (
          <option key={option.value} value={option.value}>
            {option.label}
          </option>
        ))}
      </select>
    </div>
  )
}
