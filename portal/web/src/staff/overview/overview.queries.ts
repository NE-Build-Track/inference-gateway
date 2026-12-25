import { useQuery } from '@tanstack/react-query'
import { readTotals } from '../../api/generated/staff.ts'
import { startOf } from '../../shared/time/time.model.ts'
import type { View } from './overview.types.ts'

export function useTotals({ days, by }: View) {
  return useQuery({
    queryKey: ['totals', days, by],
    queryFn: async ({ signal }) => {
      const start = startOf(Number(days), Date.now() / 1000)
      return { ...(await readTotals({ start_time: start, by }, { signal })), by }
    },
    // Anything done on another page can move the figures, so each visit asks again.
    staleTime: 0,
    // The figures for a time stay in place while they are divided in another way.
    placeholderData: (shown, last) => (last?.queryKey[1] === days ? shown : undefined),
  })
}
