import type { CSSProperties } from 'react'

/** How much of the whole something is, from 0 to 1, as a bar with its number. */
export function Share({ share }: { share: number }) {
  const text = share.toLocaleString(undefined, { style: 'percent', maximumFractionDigits: 1 })
  return (
    <span className="share">
      <span
        className="bar"
        style={{ '--share': Math.min(Math.max(share, 0), 1) } as CSSProperties}
      />
      <span className="number">{text}</span>
    </span>
  )
}
