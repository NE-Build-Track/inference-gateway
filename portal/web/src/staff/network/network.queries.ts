import { useMutation, useQuery } from '@tanstack/react-query'
import { addToAllowance, listRunners, readAllowance } from '../../api/generated/staff.ts'
import { useOperationId } from '../../shared/operation.ts'
import { useRefresh } from '../../shared/refresh.ts'

const ALLOWANCE = 'allowance'
/** Both change by themselves, and a page may stay open all day. */
const LIVE = { staleTime: 0, refetchInterval: 60_000 }

export function useAllowance() {
  return useQuery({
    queryKey: [ALLOWANCE],
    queryFn: ({ signal }) => readAllowance({ signal }),
    ...LIVE,
  })
}

export function useAddToAllowance() {
  const operation = useOperationId()
  return useMutation({
    mutationFn: (amount: string) => addToAllowance({ amount, operation_id: operation }),
    onSettled: useRefresh(ALLOWANCE),
  })
}

export function useRunners() {
  return useQuery({
    queryKey: ['runners'],
    queryFn: ({ signal }) => listRunners({ signal }),
    ...LIVE,
  })
}
