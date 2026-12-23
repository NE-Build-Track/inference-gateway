import { expect, test } from 'vitest'
import { keyRows, newKey } from './keys.model.ts'

const key = { scopes: ['inference'] as const, expires: null, revoked: false }

test('working keys come first, the newest at the top', () => {
  const rows = keyRows(
    [
      { ...key, id: 'a', name: 'old', created: 1 },
      { ...key, id: 'b', name: 'gone', created: 9, revoked: true },
      { ...key, id: 'c', name: 'over', created: 8, expires: 100 },
      { ...key, id: 'd', name: 'new', created: 5, expires: 101, scopes: ['admin', 'portal'] },
    ],
    100,
  )
  expect(rows.map((row) => [row.id, row.state])).toEqual([
    ['d', 'Working'],
    ['a', 'Working'],
    ['b', 'Revoked'],
    ['c', 'Expired'],
  ])
  expect(rows[0]?.allows).toBe('Manage everything, Serve the customer portal')
  expect(rows[0]?.expires?.iso).toBe('1970-01-01T00:01:41.000Z')
})

test('a key without a last day never expires', () => {
  expect(newKey({ name: 'x', allows: 'reports', until: '' })).toEqual({
    name: 'x',
    scopes: ['reports'],
    expires: null,
  })
})
