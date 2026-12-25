import { readFile } from 'node:fs/promises'
import type { Plugin } from 'vite'
import brand from '../brand/brand.json' with { type: 'json' }

const FILE = 'virtual:brand.css'

/** Puts the name in the pages, the colours in the styles, and the icon where search engines look. */
export function brandPlugin(): Plugin {
  const { name, ...colours } = brand
  const tokens = Object.entries(colours).map(([key, value]) => `--brand-${key}: ${value};`)
  return {
    name: 'brand',
    resolveId: (id) => (id === FILE ? `\0${FILE}` : undefined),
    load: (id) => (id === `\0${FILE}` ? `:root { ${tokens.join(' ')} }` : undefined),
    transformIndexHtml: { order: 'pre', handler: (html) => html.replaceAll('%BRAND%', name) },
    async generateBundle() {
      // Its address must stay the same, and an SVG is not enough for search engines.
      const source = await readFile(new URL('../brand/icon.png', import.meta.url))
      this.emitFile({ type: 'asset', fileName: 'icon.png', source })
    },
  }
}
