import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'
import { brandPlugin } from './brand.plugin.ts'

/** Two sites from one set of parts: `--mode staff` and `--mode customer`. */
export default defineConfig(({ mode }) => ({
  root: `apps/${mode}`,
  publicDir: false,
  plugins: [react(), brandPlugin()],
  // The portal's policy allows no `data:` fonts or styles, so every file stays a file.
  build: { outDir: `../../dist/${mode}`, emptyOutDir: true, assetsInlineLimit: 0 },
  server: {
    fs: { allow: ['../..', '../../../brand'] },
    proxy: { '/api': process.env.PORTAL ?? 'http://localhost:8002' },
  },
}))
