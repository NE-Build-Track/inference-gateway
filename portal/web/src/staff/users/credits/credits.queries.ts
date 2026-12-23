import { useMutation, useQuery } from '@tanstack/react-query'
import { addCredit, listCredits } from '../../../api/generated/staff.ts'
import { useOperationId } from '../../../shared/operation.ts'
import { useRefresh } from '../../../shared/refresh.ts'
import { USERS, userKey } from '../users.queries.ts'
import type { CreditDraft } from './credits.types.ts'

export function useCredits(user: string) {
  return useQuery({
    queryKey: userKey(user, 'credits'),
    queryFn: ({ signal }) => listCredits(user, { signal }),
    select: ({ data }) => data,
  })
}

export function useAddCredit(user: string) {
  const operation = useOperationId()
  return useMutation({
    mutationFn: (draft: CreditDraft) => addCredit(user, { ...draft, operation_id: operation }),
    onSettled: useRefresh(USERS),
  })
}
