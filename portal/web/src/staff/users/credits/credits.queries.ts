import { useMutation, useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { addCredit, listCredits } from '../../../api/generated/staff.ts'
import { useRefreshUsers, userKey } from '../users.queries.ts'
import type { CreditDraft } from './credits.types.ts'

export function useCredits(user: string) {
  return useQuery({
    queryKey: userKey(user, 'credits'),
    queryFn: ({ signal }) => listCredits(user, { signal }),
    select: ({ data }) => data,
  })
}

/** Every try carries the same ID, so the gateway adds the credit once however often it is sent. */
export function useAddCredit(user: string) {
  const [operation] = useState(() => crypto.randomUUID())
  return useMutation({
    mutationFn: (draft: CreditDraft) => addCredit(user, { ...draft, operation_id: operation }),
    onSettled: useRefreshUsers(),
  })
}
