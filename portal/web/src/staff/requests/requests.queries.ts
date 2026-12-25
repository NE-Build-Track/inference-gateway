import { useMutation, useQuery } from '@tanstack/react-query'
import {
  adjustRequest,
  listRequests,
  readRequest,
  reconcileRequest,
} from '../../api/generated/staff.ts'
import { useOperationId } from '../../shared/operation.ts'
import { useRefresh } from '../../shared/refresh.ts'
import { useRequestList } from '../../shared/requests/requests.queries.ts'
import { USERS } from '../users/users.queries.ts'
import { amountOf, narrowed, startOfFilter } from './requests.model.ts'
import type { Correction, Filter } from './requests.types.ts'

const REQUESTS = 'requests'

export function useRequests(filter: Filter) {
  return useRequestList({
    queryKey: [REQUESTS, 'list', filter],
    start: () => startOfFilter(filter, Date.now() / 1000),
    read: (asked, options) => listRequests({ ...asked, ...narrowed(filter) }, options),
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
