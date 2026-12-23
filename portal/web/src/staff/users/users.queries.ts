import { useInfiniteQuery, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  changeUser,
  createUser,
  listUsers,
  readUser,
  type UserChange,
} from '../../api/generated/staff.ts'
import { listing, newUser } from './users.model.ts'
import type { NewUser, Search } from './users.types.ts'

/** Everything about users starts with this, so one change brings all of it up to date. */
const USERS = 'users'
export const userKey = (id: string, ...part: string[]) => [USERS, 'one', id, ...part]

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

/** Asks again for everything about users, also when it isn't known whether a change went through. */
export function useRefreshUsers() {
  const client = useQueryClient()
  return () => client.invalidateQueries({ queryKey: [USERS] })
}

export function useAddUser() {
  return useMutation({
    mutationFn: (user: NewUser) => createUser(newUser(user)),
    onSettled: useRefreshUsers(),
  })
}

export function useChangeUser(id: string) {
  return useMutation({
    mutationFn: (change: UserChange) => changeUser(id, change),
    onSettled: useRefreshUsers(),
  })
}
