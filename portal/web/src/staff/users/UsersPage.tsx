import { useState } from 'react'
import { useNavigate, useSearchParams } from 'react-router'
import { PageHead } from '../../shared/ui/PageHead.view.tsx'
import { Ready } from '../../shared/ui/Ready.tsx'
import { AddUser } from './AddUser.view.tsx'
import { FindUsers } from './FindUsers.view.tsx'
import { UserTable } from './UserTable.view.tsx'
import { addressOf, searchIn, userRow } from './users.model.ts'
import { useAddUser, useUsers } from './users.queries.ts'

export function UsersPage() {
  const [address, setAddress] = useSearchParams()
  const [adding, setAdding] = useState(false)
  const search = searchIn(address)
  const users = useUsers(search)
  return (
    <>
      <PageHead title="Users" action="Add a user" onAction={() => setAdding(true)} />
      <FindUsers search={search} onSearch={(wanted) => setAddress(addressOf(wanted))} />
      <Ready query={users}>
        {(found) => (
          <UserTable
            users={found.map(userRow)}
            more={users.hasNextPage}
            busy={users.isFetchingNextPage}
            onMore={() => users.fetchNextPage()}
          />
        )}
      </Ready>
      {adding && <AddingUser onClose={() => setAdding(false)} />}
    </>
  )
}

function AddingUser({ onClose }: { onClose: () => void }) {
  const add = useAddUser()
  const navigate = useNavigate()
  return (
    <AddUser
      busy={add.isPending}
      problem={add.error?.message ?? null}
      onSubmit={(user) => add.mutate(user, { onSuccess: ({ id }) => navigate(`/users/${id}`) })}
      onClose={onClose}
    />
  )
}
