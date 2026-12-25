import { keepPreviousData, useInfiniteQuery, useMutation, useQuery } from '@tanstack/react-query'
import {
  addCredit,
  changeUser,
  createUser,
  inviteUser,
  listUsers,
  readUser,
  type UserChange,
} from '../../api/generated/staff.ts'
import { useOperationId } from '../../shared/operation.ts'
import { useRefresh } from '../../shared/refresh.ts'
import { invites, listing, newUser } from './users.model.ts'
import type { NewUser, Search } from './users.types.ts'

/** Everything about users starts with this, so one change brings all of it up to date. */
export const USERS = 'users'
export const userKey = (id: string, ...part: string[]) => [USERS, 'one', id, ...part] as const

export function useUsers(search: Search) {
  return useInfiniteQuery({
    queryKey: [USERS, 'list', search],
    queryFn: ({ pageParam, signal }) => listUsers(listing(search, pageParam), { signal }),
    initialPageParam: null as string | null,
    getNextPageParam: (last) => (last.has_more ? last.data.at(-1)?.id : undefined),
    select: ({ pages }) => pages.flatMap((page) => page.data),
  })
}

export function useUser(id: string) {
  return useQuery({ queryKey: userKey(id), queryFn: ({ signal }) => readUser(id, { signal }) })
}

/** The names of these users, for a list that only has their IDs. */
export function useNames(ids: string[]) {
  return useQuery({
    queryKey: [USERS, 'names', ids],
    queryFn: ({ signal }) => listUsers({ user_ids: ids, limit: 1000 }, { signal }),
    enabled: ids.length > 0,
    // A longer list keeps the names it had while it asks for the new ones.
    placeholderData: keepPreviousData,
    select: ({ data }) => new Map(data.map((user) => [user.id, user.name])),
  })
}

/** Adds the user, then the credit, and then sends the invitation. */
export function useAddUser() {
  const operation = useOperationId()
  const finish = async (id: string, draft: NewUser) => {
    if (draft.credit) {
      const reason = 'First credit'
      await addCredit(id, { amount: draft.credit, reason, operation_id: operation })
    }
    if (invites(draft)) await inviteUser(id)
    return null
  }
  return useMutation({
    mutationFn: async (draft: NewUser) => {
      const { id } = await createUser(newUser(draft))
      // The user is there now, so what goes wrong from here on must not look like a failed try.
      return { id, problem: await finish(id, draft).catch((error: Error) => error.message) }
    },
    onSettled: useRefresh(USERS),
  })
}

export function useInvite(id: string) {
  return useMutation({ mutationFn: () => inviteUser(id) })
}

export function useChangeUser(id: string) {
  return useMutation({
    mutationFn: (change: UserChange) => changeUser(id, change),
    onSettled: useRefresh(USERS),
  })
}
