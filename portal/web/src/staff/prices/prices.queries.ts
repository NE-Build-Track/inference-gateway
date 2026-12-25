import { useMutation, useQuery } from '@tanstack/react-query'
import { listPrices, type NewPrice, retirePrice, setPrice } from '../../api/generated/staff.ts'
import { useRefresh } from '../../shared/refresh.ts'

const PRICES = 'prices'

export function usePrices() {
  return useQuery({
    queryKey: [PRICES],
    queryFn: ({ signal }) => listPrices({ signal }),
    select: ({ data }) => data,
  })
}

export function useSetPrice() {
  return useMutation({
    mutationFn: (price: NewPrice) => setPrice(price),
    onSettled: useRefresh(PRICES),
  })
}

export function useRetirePrice() {
  return useMutation({
    mutationFn: (version: string) => retirePrice(version),
    onSettled: useRefresh(PRICES),
  })
}
