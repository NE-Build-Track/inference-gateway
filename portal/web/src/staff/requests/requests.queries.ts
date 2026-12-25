import { useInfiniteQuery, useMutation, useQuery } from '@tanstack/react-query'
import {
  adjustRequest,
  listRequests,
  readRequest,
  reconcileRequest,
} from '../../api/generated/staff.ts'
import { useOperationId } from '../../shared/operation.ts'
import { useRefresh } from '../../shared/refresh.ts'
import { USERS } from '../users/users.queries.ts'
import { amountOf, firstPosition, listing, type Position } from './requests.model.ts'
import type { Correction, Filter } from './requests.types.ts'

const REQUESTS = 'requests'

export function useRequests(filter: Filter) {
  return useInfiniteQuery({
    queryKey: [REQUESTS, 'list', filter],
    queryFn: async ({ pageParam, signal }) => {
      const position = pageParam ?? firstPosition(filter, Date.now() / 1000)
      const found = await listRequests(listing(filter, position), { signal })
      return { ...found, start: position.start }
    },
    initialPageParam: null as Position | null,
    getNextPageParam: ({ has_more, next_page, start }) =>
      has_more ? { start, page: next_page } : undefined,
    select: ({ pages }) => pages.flatMap((page) => page.data),
  })
}

export function useRequest(id: string) {
  return useQuery({
    queryKey: [REQUESTS, 'one', id],
    queryFn: ({ signal }) => readRequest(id, { signal }),
  })
}

export function useCorrect(id: string) {
  const operation = useOperationId()
  return useMutation({
    mutationFn: (draft: Correction) =>
      adjustRequest(id, {
        amount: amountOf(draft),
        reason: draft.reason,
        operation_id: operation,
      }),
    // A correction can move the user's balance too.
    onSettled: useRefresh(REQUESTS, USERS),
  })
}

export function useLookUpCost(id: string) {
  return useMutation({ mutationFn: () => reconcileRequest(id) })
}
