import { createKey, listKeys, revokeKey, rotateKey } from '../../../api/generated/staff.ts'
import { Keys } from '../../../shared/keys/Keys.tsx'
import type { KeyCalls } from '../../../shared/keys/keys.queries.ts'
import { Section } from '../../../shared/ui/Section.view.tsx'
import { userKey } from '../users.queries.ts'

function callsFor(user: string): KeyCalls {
  return {
    queryKey: userKey(user, 'keys'),
    list: (options) => listKeys(user, options),
    create: (key) => createKey(user, key),
    rotate: (key) => rotateKey(key),
    revoke: (key) => revokeKey(key),
  }
}

export function KeysSection({ user }: { user: string }) {
  return (
    <Keys calls={callsFor(user)}>
      {(list, onCreate) => (
        <Section title="Keys" action="Create a key" onAction={onCreate}>
          {list}
        </Section>
      )}
    </Keys>
  )
}
