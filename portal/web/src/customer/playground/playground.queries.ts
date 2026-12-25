import { useQuery } from '@tanstack/react-query'
import { pricesForSale, readConnection, servedModels } from '../../api/generated/customer.ts'
import { offersOf } from './playground.model.ts'

/**
 * The models that could be used when the playground was opened, and what for. A runner may have one
 * place only. Read again meanwhile, the list would be without the model that somebody is using.
 */
export function useOffers() {
  return useQuery({
    queryKey: ['offers'],
    queryFn: ({ signal }) => Promise.all([servedModels({ signal }), pricesForSale({ signal })]),
    select: ([served, prices]) => offersOf(served.data, prices.data),
    refetchOnWindowFocus: false,
    refetchOnReconnect: false,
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
