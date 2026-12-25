import { Link } from 'react-router'

export type SwitchProps = {
  /** What is chosen here, such as "Time". */
  label: string
  options: readonly { label: string; to: string; current: boolean }[]
}

/** Links to the same page seen another way. */
export function Switch({ label, options }: SwitchProps) {
  return (
    <nav aria-label={label} className="switch">
      <ul>
        {options.map((option) => (
          <li key={option.to}>
            <Link to={option.to} aria-current={option.current ? 'true' : undefined}>
              {option.label}
            </Link>
          </li>
        ))}
      </ul>
    </nav>
  )
}
