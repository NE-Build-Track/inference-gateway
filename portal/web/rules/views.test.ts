import assert from 'node:assert/strict'
import { spawnSync } from 'node:child_process'
import { mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { dirname, join } from 'node:path'
import { after, test } from 'node:test'

const folder = mkdtempSync(join(tmpdir(), 'rules-'))
after(() => rmSync(folder, { recursive: true }))
const { vcs: _, $schema: __, ...rules } = JSON.parse(readFileSync('biome.json', 'utf8'))
writeFileSync(join(folder, 'biome.json'), JSON.stringify(rules))

/** What our lint rules say about `code` in a file at `path`. Nothing, if it passes. */
function lint(path: string, code: string): string {
  const file = join(folder, path)
  mkdirSync(dirname(file), { recursive: true })
  writeFileSync(file, code)
  const run = spawnSync('biome', ['lint', path], { cwd: folder, encoding: 'utf8' })
  return run.status === 0 ? '' : run.stdout + run.stderr
}

const VIEW = 'src/staff/users/UserTable.view.tsx'

const forbidden = {
  'loads data itself':
    "import { useQuery } from '@tanstack/react-query'\nexport const V = useQuery\n",
  'imports the queries':
    "import { useUsers } from './users.queries.ts'\nexport const V = useUsers\n",
  'imports the model': "import { toRow } from './users.model.ts'\nexport const V = toRow\n",
  'imports the client':
    "import { listUsers } from '../../api/generated/staff.ts'\nexport const V = listUsers\n",
  'calls fetch': "export const V = () => fetch('/api/users')\n",
}

for (const [what, code] of Object.entries(forbidden)) {
  test(`a view that ${what} fails`, () => {
    assert.match(lint(VIEW, code), /A view takes props|Only src\/api\/request\.ts/)
  })
}

test('a view with props only passes', () => {
  assert.equal(
    lint(VIEW, 'export function V({ a }: { a: string }) {\n  return <p>{a}</p>\n}\n'),
    '',
  )
})

test('a page may use the queries and the model, but not fetch', () => {
  const page = 'src/staff/users/UsersPage.tsx'
  assert.equal(lint(page, forbidden['imports the queries']), '')
  assert.equal(lint(page, forbidden['imports the model']), '')
  assert.match(lint(page, forbidden['calls fetch']), /Only src\/api\/request\.ts/)
})
