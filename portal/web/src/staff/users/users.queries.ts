import { keepPreviousData, useInfiniteQuery, useMutation, useQuery } from '@tanstack/react-query'
import {
  changeUser,
  createUser,
  listUsers,
  readUser,
  type UserChange,
} from '../../api/generated/staff.ts'
import { useRefresh } from '../../shared/refresh.ts'
import { listing, newUser } from './users.model.ts'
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

export function useAddUser() {
  return useMutation({
    mutationFn: (user: NewUser) => createUser(newUser(user)),
    onSettled: useRefresh(USERS),
  })
}

export function useChangeUser(id: string) {
  return useMutation({
    mutationFn: (change: UserChange) => changeUser(id, change),
    onSettled: useRefresh(USERS),
  })
}
