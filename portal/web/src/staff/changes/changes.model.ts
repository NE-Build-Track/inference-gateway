import type { ChangeRecord } from '../../api/generated/staff.ts'
import { moment } from '../../shared/time/time.model.ts'
import type { ChangeRow } from './changes.types.ts'

const ACTIONS: Record<string, string> = {
  'user.create': 'Added a user',
  'user.change': 'Changed a user',
  'credit.add': 'Added credit',
  'key.create': 'Created a key',
  'key.rotate': 'Replaced a key',
  'key.revoke': 'Revoked a key',
  'price.set': 'Set a price',
  'price.retire': 'Stopped selling at a price',
  'request.adjust': 'Corrected a charge',
  'request.reconcile': 'Looked up a network cost again',
  'allowance.add': 'Added to the allowance',
}

/** The one user a change is about, or null. */
function userOf({ action, target, detail }: ChangeRecord): string | null {
  const owner = action.startsWith('key.') ? detail.user_id : null
  if (typeof owner === 'string') return owner
  return /^(user|credit)\./.test(action) ? target : null
}

export function usersIn(changes: readonly ChangeRecord[]): string[] {
  return [...new Set(changes.flatMap((change) => userOf(change) ?? []))].toSorted()
}

function targetOf(change: ChangeRecord, names: ReadonlyMap<string, string>): ChangeRow['target'] {
  const user = userOf(change)
  if (user) return { text: names.get(user) ?? user, to: `/users/${encodeURIComponent(user)}` }
  const target = change.target ?? ''
  const to = change.action.startsWith('request.') ? `/requests/${encodeURIComponent(target)}` : null
  return { text: target, to }
}

/** The rest of what was recorded. IDs that the other columns stand for are left out. */
function detailOf({ detail }: ChangeRecord): string {
  return Object.entries(detail)
    .filter(([name]) => name !== 'user_id' && name !== 'operation_id')
    .map(([name, value]) => {
      if (name === 'disabled') return value ? 'disabled' : 'enabled'
      return `${name}: ${Array.isArray(value) ? value.join(', ') : value}`
    })
    .join('; ')
}

export function changeRow(change: ChangeRecord, names: ReadonlyMap<string, string>): ChangeRow {
  const { id, created, staff, actor, action } = change
  return {
    id,
    at: moment(created),
    who: staff ?? (actor === 'cli' ? 'The gateway command' : `Key ${actor}`),
    what: ACTIONS[action] ?? action,
    target: targetOf(change, names),
    detail: detailOf(change),
  }
}
