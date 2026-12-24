import { afterEach, expect, test } from 'vitest'
import { render } from 'vitest-browser-react'
import type { ChangeRecord } from '../../api/generated/staff.ts'
import { answers, ann as zoe } from '../../test/answers.ts'
import { StaffApp } from '../StaffApp.tsx'
import { changeRow } from './changes.model.ts'

const change: ChangeRecord = {
  id: 1,
  created: 1_790_000_000,
  actor: 'key_9',
  staff: 'zoe@example.com',
  action: 'credit.add',
  target: 'user_1',
  detail: { amount: '20', operation_id: 'op-1' },
}
const NAMES = new Map([['user_1', 'Ann']])

afterEach(() => history.replaceState(null, '', '/'))

test.each<[Partial<ChangeRecord>, string[], string | null]>([
  [{}, ['zoe@example.com', 'Added credit', 'Ann', 'amount: 20'], '/users/user_1'],
  [
    { staff: null, actor: 'cli', action: 'user.change', detail: { disabled: true } },
    ['The gateway command', 'Changed a user', 'Ann', 'disabled'],
    '/users/user_1',
  ],
  [
    { staff: null, action: 'user.change', target: 'user_7', detail: { disabled: false } },
    ['Key key_9', 'Changed a user', 'user_7', 'enabled'],
    '/users/user_7',
  ],
  [
    {
      action: 'key.create',
      target: 'key_2',
      detail: { user_id: 'user_1', scopes: ['inference', 'reports'] },
    },
    ['zoe@example.com', 'Created a key', 'Ann', 'scopes: inference, reports'],
    '/users/user_1',
  ],
  [
    { action: 'key.revoke', target: 'key_2', detail: {} },
    ['zoe@example.com', 'Revoked a key', 'key_2', ''],
    null,
  ],
  [
    { action: 'request.adjust', target: 'req/1' },
    ['zoe@example.com', 'Corrected a charge', 'req/1', 'amount: 20'],
    '/requests/req%2F1',
  ],
  [
    { action: 'price.set', target: 'v1', detail: { model: 'chat' } },
    ['zoe@example.com', 'Set a price', 'v1', 'model: chat'],
    null,
  ],
  [
    { action: 'allowance.add', target: null },
    ['zoe@example.com', 'Added to the allowance', '', 'amount: 20'],
    null,
  ],
  [
    { action: 'moon.land', target: null, detail: {} },
    ['zoe@example.com', 'moon.land', '', ''],
    null,
  ],
])('puts a change into words: %j', (given, words, to) => {
  const { who, what, target, detail } = changeRow({ ...change, ...given }, NAMES)
  expect([who, what, target.text, detail]).toEqual(words)
  expect(target.to).toBe(to)
})

test('lists the newest changes with names, and older ones on request', async () => {
  const many = Array.from({ length: 50 }, (_, i) => ({ ...change, id: 60 - i }))
  answers({
    'GET /api/session': zoe,
    'GET /api/audit?limit=50': { body: { data: many } },
    'GET /api/audit?limit=50&before=11': {
      body: { data: [{ ...change, id: 3, action: 'user.create', detail: {} }] },
    },
    'GET /api/users?user_ids=user_1&limit=1000': {
      body: { data: [{ id: 'user_1', name: 'Ann' }], has_more: false },
    },
  })
  history.replaceState(null, '', '/changes')
  const page = await render(<StaffApp />)
  await expect.element(page.getByRole('link', { name: 'Ann' }).first()).toBeVisible()
  await page.getByRole('button', { name: 'Show more' }).click()
  await expect.element(page.getByRole('cell', { name: 'Added a user' })).toBeVisible()
  expect(page.getByRole('row').elements()).toHaveLength(52)
  await expect.element(page.getByRole('button', { name: 'Show more' })).not.toBeInTheDocument()
})
