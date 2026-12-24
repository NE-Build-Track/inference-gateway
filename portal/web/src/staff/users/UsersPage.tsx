import { useState } from 'react'
import { useNavigate, useSearchParams } from 'react-router'
import { PageHead } from '../../shared/ui/PageHead.view.tsx'
import { Ready } from '../../shared/ui/Ready.tsx'
import { AddUser } from './AddUser.view.tsx'
import { ConfirmUser, HalfDone } from './ConfirmUser.view.tsx'
import { FindUsers } from './FindUsers.view.tsx'
import { UserTable } from './UserTable.view.tsx'
import { addPlan, addressOf, EMPTY, searchIn, userRow } from './users.model.ts'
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

/** First the form, and then what it will do. */
function AddingUser({ onClose }: { onClose: () => void }) {
  const [draft, setDraft] = useState(EMPTY)
  const [ready, setReady] = useState(false)
  const add = useAddUser()
  const navigate = useNavigate()
  const open = (id: string) => navigate(`/users/${encodeURIComponent(id)}`)
  if (add.data?.problem) {
    const { id, problem } = add.data
    return <HalfDone name={draft.name} problem={problem} onOpen={() => open(id)} />
  }
  if (!ready) {
    return (
      <AddUser
        draft={draft}
        onSubmit={(given) => {
          setDraft(given)
          setReady(true)
        }}
        onClose={onClose}
      />
    )
  }
  return (
    <ConfirmUser
      name={draft.name}
      facts={addPlan(draft)}
      busy={add.isPending}
      problem={add.error?.message ?? null}
      onConfirm={() =>
        add.mutate(draft, { onSuccess: ({ id, problem }) => problem === null && open(id) })
      }
      onBack={() => {
        add.reset()
        setReady(false)
      }}
      onClose={onClose}
    />
  )
}
