import { useMutation, useQuery } from '@tanstack/react-query'
import { createKey, listKeys, revokeKey, rotateKey } from '../../../api/generated/staff.ts'
import { newKey } from '../../../shared/keys/keys.model.ts'
import type { NewKeyValues } from '../../../shared/keys/keys.types.ts'
import { useRefresh } from '../../../shared/refresh.ts'
import { USERS, userKey } from '../users.queries.ts'

export function useKeys(user: string) {
  return useQuery({
    queryKey: userKey(user, 'keys'),
    queryFn: ({ signal }) => listKeys(user, { signal }),
    select: ({ data }) => data,
  })
}

/** An answer with a secret is forgotten as soon as nothing shows it. */
const FORGET = { gcTime: 0 }

export function useCreateKey(user: string) {
  return useMutation({
    ...FORGET,
    mutationFn: (values: NewKeyValues) => createKey(user, newKey(values)),
    onSettled: useRefresh(USERS),
  })
}

export function useRotateKey() {
  return useMutation({
    ...FORGET,
    mutationFn: (key: string) => rotateKey(key),
    onSettled: useRefresh(USERS),
  })
}

export function useRevokeKey() {
  return useMutation({ mutationFn: (key: string) => revokeKey(key), onSettled: useRefresh(USERS) })
}
