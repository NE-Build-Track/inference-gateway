import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'
import { brandPlugin } from './brand.plugin.ts'

const APP = (mode: string) => `apps/${mode}/index.html`

/** Two sites from one set of parts: `--mode staff` and `--mode customer`. */
export default defineConfig(({ mode }) => ({
  root: `apps/${mode}`,
  publicDir: false,
  plugins: [react(), brandPlugin()],
  // The portal's policy allows no `data:` fonts or styles, so every file stays a file.
  build: {
    outDir: `../../dist/${mode}`,
    emptyOutDir: true,
    assetsInlineLimit: 0,
    // Every browser we support preloads modules itself, so the page of models needs no script.
    modulePreload: { polyfill: false },
    rolldownOptions: {
      input: mode === 'customer' ? [APP(mode), `apps/${mode}/models/index.html`] : [APP(mode)],
    },
  },
  server: {
    fs: { allow: ['../..', '../../../brand'] },
    proxy: { '/api': { target: process.env.PORTAL ?? 'http://localhost:8002', ws: true } },
  },
}))
