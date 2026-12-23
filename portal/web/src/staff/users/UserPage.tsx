import { useState } from 'react'
import { useParams } from 'react-router'
import type { User } from '../../api/generated/staff.ts'
import { Ready } from '../../shared/ui/Ready.tsx'
import { ConfirmAccess, ConfirmBilling } from './ConfirmUserChange.view.tsx'
import { BalanceSection } from './credits/BalanceSection.tsx'
import { EditUser } from './EditUser.view.tsx'
import { KeysSection } from './keys/KeysSection.tsx'
import { UserSummary } from './UserSummary.view.tsx'
import { userDetails } from './users.model.ts'
import { useChangeUser, useUser } from './users.queries.ts'
import type { UserChange } from './users.types.ts'

export function UserPage() {
  const { id = '' } = useParams()
  const user = useUser(id)
  const [changing, setChanging] = useState<UserChange | null>(null)
  return (
    <Ready query={user}>
      {(found) => (
        <>
          <UserSummary user={userDetails(found)} onChange={setChanging} />
          <BalanceSection user={found} />
          <KeysSection user={found.id} />
          {changing && (
            <ChangingUser user={found} what={changing} onClose={() => setChanging(null)} />
          )}
        </>
      )}
    </Ready>
  )
}

type ChangingUserProps = { user: User; what: UserChange; onClose: () => void }

function ChangingUser({ user, what, onClose }: ChangingUserProps) {
  const change = useChangeUser(user.id)
  const save = (values: Parameters<typeof change.mutate>[0]) =>
    change.mutate(values, { onSuccess: onClose })
  const common = {
    user: userDetails(user),
    busy: change.isPending,
    problem: change.error?.message ?? null,
    onClose,
  }
  if (what === 'details') {
    return (
      <EditUser {...common} onSubmit={({ name, email }) => save({ name, email: email || null })} />
    )
  }
  if (what === 'access') {
    return <ConfirmAccess {...common} onConfirm={() => save({ disabled: !user.disabled })} />
  }
  const billing = user.billing === 'prepaid' ? 'unlimited' : 'prepaid'
  return <ConfirmBilling {...common} onConfirm={() => save({ billing })} />
}
