import type { Moment } from '../time/time.types.ts'

export function When({ at }: { at: Moment }) {
  return <time dateTime={at.iso}>{at.text}</time>
}
