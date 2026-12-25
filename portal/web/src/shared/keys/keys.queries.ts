import { useMutation, useQuery } from '@tanstack/react-query'
import { useRefresh } from '../refresh.ts'
import { newKey } from './keys.model.ts'
import type { Key, NewKeyValues } from './keys.types.ts'

type Issued = { secret: string }
/** How to reach somebody's keys. Staff and customers have calls of their own. */
export type KeyCalls = {
  /** Where the list is kept. A change asks again for all that is kept under the first part. */
  queryKey: readonly [string, ...string[]]
  list: (options: { signal: AbortSignal }) => Promise<{ data: Key[] }>
  create: (key: ReturnType<typeof newKey>) => Promise<Issued>
  rotate: (key: string) => Promise<Issued>
  revoke: (key: string) => Promise<unknown>
}

export function useKeys({ queryKey, list }: KeyCalls) {
  return useQuery({
    queryKey,
    queryFn: ({ signal }) => list({ signal }),
    select: ({ data }) => data,
  })
}

/** An answer with a secret is forgotten as soon as nothing shows it. */
const FORGET = { gcTime: 0 }

export function useCreateKey({ queryKey, create }: KeyCalls) {
  return useMutation({
    ...FORGET,
    mutationFn: (values: NewKeyValues) => create(newKey(values)),
    onSettled: useRefresh(queryKey[0]),
  })
}

export function useRotateKey({ queryKey, rotate }: KeyCalls) {
  return useMutation({ ...FORGET, mutationFn: rotate, onSettled: useRefresh(queryKey[0]) })
}

export function useRevokeKey({ queryKey, revoke }: KeyCalls) {
  return useMutation({ mutationFn: revoke, onSettled: useRefresh(queryKey[0]) })
}
