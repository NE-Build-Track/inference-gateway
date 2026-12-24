import { endOf, moment } from '../time/time.model.ts'
import type { Key, KeyRow, NewKeyValues } from './keys.types.ts'

const ALLOWS: Record<Key['scopes'][number], string> = {
  inference: 'Call models',
  reports: 'Read usage',
  admin: 'Manage everything',
  portal: 'Serve the customer portal',
}

function stateOf({ revoked, expires }: Key, now: number): KeyRow['state'] {
  if (revoked) return 'Revoked'
  return expires !== null && expires <= now ? 'Expired' : 'Working'
}

/** The working keys first, and the newest of them at the top. */
export function keyRows(keys: readonly Key[], now: number): KeyRow[] {
  const works = (key: Key) => Number(stateOf(key, now) === 'Working')
  return keys
    .toSorted((a, b) => works(b) - works(a) || b.created - a.created)
    .map((key) => ({
      id: key.id,
      name: key.name,
      allows: key.scopes.map((scope) => ALLOWS[scope]).join(', '),
      created: moment(key.created),
      expires: key.expires === null ? null : moment(key.expires),
      state: stateOf(key, now),
    }))
}

/** `allows` holds the permissions with commas between them. */
export function newKey({ name, allows, until }: NewKeyValues) {
  return {
    name,
    scopes: allows.split(',') as ('inference' | 'reports')[],
    expires: until ? endOf(until) : null,
  }
}
