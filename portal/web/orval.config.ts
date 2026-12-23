import { defineConfig } from 'orval'

const from = (name: string) => ({
  input: `./api/${name}.json`,
  output: {
    target: `./src/api/generated/${name}.ts`,
    client: 'fetch' as const,
    mode: 'single' as const,
    override: {
      mutator: { path: './src/api/request.ts', name: 'request' },
      fetch: { includeHttpResponseReturnType: false },
    },
  },
})

export default defineConfig({
  session: from('session'),
  staff: from('staff'),
  customer: from('customer'),
})
