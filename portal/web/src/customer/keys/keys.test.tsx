import { afterEach, beforeEach, expect, test, vi } from 'vitest'
import { render } from 'vitest-browser-react'
import type { CustomerKey } from '../../api/generated/customer.ts'
import { ann, answers, refusal } from '../../test/answers.ts'
import { CustomerApp } from '../CustomerApp.tsx'

const key: CustomerKey = {
  id: 'key/1',
  name: 'Laptop',
  scopes: ['inference'],
  created: 1_798_000_000,
  expires: null,
  revoked: false,
}
const listed = (...keys: CustomerKey[]) => ({ body: { data: keys } })
const issued = { status: 201, body: { key_id: 'key_2', secret: 'gw_new' } }

beforeEach(() => history.replaceState(null, '', '/keys'))
afterEach(() => history.replaceState(null, '', '/'))

test('a customer makes a key, and sees its secret once', async () => {
  vi.spyOn(navigator.clipboard, 'writeText').mockResolvedValue()
  const asked = answers({
    'GET /api/session': ann,
    'GET /api/keys': [listed(), listed({ ...key, name: 'Server' })],
    'POST /api/keys': [refusal(409, 'You already have 50 working keys'), issued],
  })
  const page = await render(<CustomerApp />)
  await expect.element(page.getByText('There are no keys yet.')).toBeVisible()
  await page.getByRole('button', { name: 'Create a key' }).click()
  await page.getByLabelText('Name').fill('Server')
  await page.getByRole('button', { name: 'Create', exact: true }).click()
  await expect
    .element(page.getByRole('alert'))
    .toHaveTextContent('You already have 50 working keys')
  await page.getByRole('button', { name: 'Create', exact: true }).click()
  await expect.element(page.getByText('gw_new')).toBeVisible()
  await page.getByRole('button', { name: 'I have it' }).click()
  await expect.element(page.getByText('gw_new')).not.toBeInTheDocument()
  await expect.element(page.getByRole('rowheader', { name: 'Server' })).toBeVisible()
  expect(asked.filter((one) => one.call === 'POST /api/keys').at(-1)?.body).toEqual({
    name: 'Server',
    scopes: ['inference'],
    expires: null,
  })
})

test('a customer replaces a key, and ends one', async () => {
  const asked = answers({
    'GET /api/session': ann,
    'GET /api/keys': [listed(key), listed(key), listed({ ...key, revoked: true })],
    'POST /api/keys/key%2F1/rotate': issued,
    'POST /api/keys/key%2F1/revoke': { body: { ok: true } },
  })
  const page = await render(<CustomerApp />)
  await page.getByRole('button', { name: 'Replace Laptop' }).click()
  await page.getByRole('button', { name: 'Replace', exact: true }).click()
  await expect.element(page.getByText('gw_new')).toBeVisible()
  await page.getByRole('button', { name: 'I have it' }).click()
  await page.getByRole('button', { name: 'Revoke Laptop' }).click()
  await page.getByRole('button', { name: 'Revoke', exact: true }).click()
  await expect.element(page.getByText('Revoked')).toBeVisible()
  expect(asked.filter((one) => one.call.startsWith('POST')).map((one) => one.call)).toEqual([
    'POST /api/keys/key%2F1/rotate',
    'POST /api/keys/key%2F1/revoke',
  ])
})
