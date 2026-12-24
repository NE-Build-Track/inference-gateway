import {
  createCustomerKey,
  customerKeys,
  revokeCustomerKey,
  rotateCustomerKey,
} from '../../api/generated/customer.ts'
import { Keys } from '../../shared/keys/Keys.tsx'
import type { KeyCalls } from '../../shared/keys/keys.queries.ts'
import { PageHead } from '../../shared/ui/PageHead.view.tsx'

const CALLS: KeyCalls = {
  queryKey: ['keys'],
  list: (options) => customerKeys(options),
  create: (key) => createCustomerKey(key),
  rotate: (key) => rotateCustomerKey(key),
  revoke: (key) => revokeCustomerKey(key),
}

export function KeysPage() {
  return (
    <Keys calls={CALLS}>
      {(list, onCreate) => (
        <>
          <PageHead title="Keys" action="Create a key" onAction={onCreate} />
          {list}
        </>
      )}
    </Keys>
  )
}
