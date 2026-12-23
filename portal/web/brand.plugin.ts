import type { Plugin } from 'vite'
import brand from '../brand/brand.json' with { type: 'json' }

const FILE = 'virtual:brand.css'

/** Puts the name in the page and the colours in the styles, so `../brand` is the one place for both. */
export function brandPlugin(): Plugin {
  const { name, ...colours } = brand
  const tokens = Object.entries(colours).map(([key, value]) => `--brand-${key}: ${value};`)
  return {
    name: 'brand',
    resolveId: (id) => (id === FILE ? `\0${FILE}` : undefined),
    load: (id) => (id === `\0${FILE}` ? `:root { ${tokens.join(' ')} }` : undefined),
    transformIndexHtml: (html) => html.replaceAll('%BRAND%', name),
  }
}
