import { useQuery } from '@tanstack/react-query'
import {
  customerBalance,
  customerCredits,
  pricesForSale,
  readConnection,
} from '../../api/generated/customer.ts'
import { accountOf, samplesFor } from './home.model.ts'

/** The balance and the credits that made it. */
export function useAccount() {
  return useQuery({
    queryKey: ['account'],
    queryFn: ({ signal }) =>
      Promise.all([customerBalance({ signal }), customerCredits({ signal })]),
    select: ([balance, credits]) => accountOf(balance, credits.data),
    // The customer's programs spend from it all the time.
    staleTime: 0,
  })
}

export function useSamples() {
  return useQuery({
    queryKey: ['samples'],
    queryFn: ({ signal }) => Promise.all([readConnection({ signal }), pricesForSale({ signal })]),
    select: ([connection, prices]) => samplesFor(connection.api_url, prices.data),
  })
}
