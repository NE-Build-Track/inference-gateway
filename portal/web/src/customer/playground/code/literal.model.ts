export type Style = {
  step: string
  words: Record<'true' | 'false' | 'null', string>
  /** One named part of an object. */
  pair: (name: string, value: string) => string
  /** One of the person's own files, by its name in quotes. */
  file: (name: string) => string
}

export const PYTHON: Style = {
  step: '    ',
  words: { true: 'True', false: 'False', null: 'None' },
  pair: (name, value) => `${JSON.stringify(name)}: ${value}`,
  file: (name) => `open(${name}, "rb")`,
}
export const JAVASCRIPT: Style = {
  step: '  ',
  words: { true: 'true', false: 'false', null: 'null' },
  pair: (name, value) => `${/^[a-z_]\w*$/i.test(name) ? name : JSON.stringify(name)}: ${value}`,
  file: (name) => `createReadStream(${name})`,
}

const WIDTH = 72

/**
 * Parts between two brackets: on one line if they fit there, and otherwise on a line each.
 * `before` is what stands on the first line already.
 */
export function between(
  brackets: string,
  parts: string[],
  { step }: Style,
  depth = 0,
  before = '',
): string {
  const [open, close] = brackets
  const line = `${open}${parts.join(', ')}${close}`
  const margin = step.repeat(depth)
  if (margin.length + before.length + line.length <= WIDTH && !line.includes('\n')) return line
  return `${open}\n${parts.map((part) => `${margin}${step}${part},\n`).join('')}${margin}${close}`
}

/** A value as somebody would write it in a program. */
export function literal(value: unknown, style: Style, depth = 0, before = ''): string {
  if (typeof value === 'string' || typeof value === 'number') return JSON.stringify(value)
  if (value instanceof File) return style.file(JSON.stringify(value.name))
  if (typeof value !== 'object' || value === null) return style.words[`${value as boolean | null}`]
  const deeper = (part: unknown) => literal(part, style, depth + 1)
  if (Array.isArray(value)) return between('[]', value.map(deeper), style, depth, before)
  const pairs = Object.entries(value).map(([name, part]) => style.pair(name, deeper(part)))
  return between('{}', pairs, style, depth, before)
}
