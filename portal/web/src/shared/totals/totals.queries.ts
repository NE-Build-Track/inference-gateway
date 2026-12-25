import { useQuery } from '@tanstack/react-query'
import { startOf } from '../time/time.model.ts'
import type { View, Way } from './totals.types.ts'

type Asked<W extends Way> = { start_time: number; by: W }

/** The figures for some days, divided in one way. `read` asks the gateway. */
export function useTotals<W extends Way, Found>(
  { days, by }: View<W>,
  read: (asked: Asked<W>, options: { signal: AbortSignal }) => Promise<Found>,
) {
  return useQuery({
    queryKey: ['totals', days, by],
    queryFn: async ({ signal }) => {
      const start = startOf(Number(days), Date.now() / 1000)
      return { ...(await read({ start_time: start, by }, { signal })), by }
    },
    // Anything done elsewhere can move the figures, so each visit asks again.
    staleTime: 0,
    // The figures for a time stay in place while they are divided in another way.
    placeholderData: (shown, last) => (last?.queryKey[1] === days ? shown : undefined),
  })
}
