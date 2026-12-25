import { useQuery } from '@tanstack/react-query'
import { pricesForSale, readConnection, servedModels } from '../../api/generated/customer.ts'
import { offersOf } from './playground.model.ts'

/** The models that can be used now, and what for. */
export function useOffers() {
  return useQuery({
    queryKey: ['offers'],
    queryFn: ({ signal }) => Promise.all([servedModels({ signal }), pricesForSale({ signal })]),
    select: ([served, prices]) => offersOf(served.data, prices.data),
  })
}

/** Where a customer's own program connects. */
export function useApiUrl() {
  return useQuery({
    queryKey: ['connection'],
    queryFn: ({ signal }) => readConnection({ signal }),
    select: ({ api_url }) => api_url,
  })
}
