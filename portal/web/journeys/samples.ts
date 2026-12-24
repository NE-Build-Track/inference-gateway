import { execFile } from 'node:child_process'
import { mkdir, readFile, rm } from 'node:fs/promises'
import { join, resolve } from 'node:path'
import { promisify } from 'node:util'
import type { Page } from '@playwright/test'
import { CUSTOMER } from './portal.ts'

const run = promisify(execFile)
/** Playwright asks for colours, which Node would add to what it prints. */
const PLAIN = { ...process.env, FORCE_COLOR: '0' }
const SERVER = resolve('../server')

type Programs = { python: string; javascript: string }

export async function newKey(page: Page): Promise<string> {
  await page.goto(`${CUSTOMER}/keys`)
  await page.getByRole('button', { name: 'Create a key' }).click()
  await page.getByLabel('Name').fill('Samples')
  await page.getByRole('button', { name: 'Create', exact: true }).click()
  const secret = (await page.locator('.secret').textContent()) ?? ''
  await page.getByRole('button', { name: 'I have it' }).click()
  return secret
}

/** The two programs that the page gives for a request. */
export async function samples(page: Page): Promise<Programs> {
  const [python = '', javascript = ''] = await page
    .getByRole('region', { name: 'Code for this request' })
    .locator('code')
    .allTextContents()
  return { python, javascript }
}

/** What the home page's examples print, in its order, once a key is put in. The last is a command. */
export async function printedAtHome(codes: string[], key: string): Promise<string[]> {
  const typed = codes.map((code) => code.replace('your key', key))
  const python = ['run', '--no-sync', '--project', SERVER, 'python', '-c']
  const said = typed.map((code) =>
    code.startsWith('curl')
      ? run('bash', ['-c', code], { env: PLAIN })
      : run('uv', [...python, code], { env: PLAIN }),
  )
  return (await Promise.all(said)).map(({ stdout }) => stdout)
}

/** Each program as a customer would run it in a folder, once a key is put in. It gives what it prints. */
function runs(code: Programs, key: string, cwd: string): (() => Promise<string>)[] {
  const python = code.python.replace('your key', key)
  const javascript = code.javascript.replace('your key', key)
  const uv = ['run', '--no-sync', '--project', SERVER, 'python', '-c', python]
  const node = ['--input-type=module', '--eval', javascript]
  return [
    async () => (await run('uv', uv, { cwd, env: PLAIN })).stdout,
    async () => (await run('node', node, { cwd, env: PLAIN })).stdout,
  ]
}

export async function printed(code: Programs, key: string, folder: string): Promise<string[]> {
  await mkdir(folder, { recursive: true })
  return Promise.all(runs(code, key, folder).map((program) => program()))
}

/** What each prints, one after the other. A customer may hold one call at a time. */
export async function printedInTurn(...given: Parameters<typeof printed>): Promise<string[]> {
  await mkdir(given[2], { recursive: true })
  const said: string[] = []
  for (const program of runs(...given)) said.push(await program())
  return said
}

/** The file that each program makes. They run in turn, because both give it the same name. */
export async function made(
  code: Programs,
  key: string,
  folder: string,
  name: string,
): Promise<Buffer[]> {
  const files: Buffer[] = []
  for (const program of runs(code, key, folder)) {
    await rm(join(folder, name), { force: true })
    await program()
    files.push(await readFile(join(folder, name)))
  }
  return files
}
