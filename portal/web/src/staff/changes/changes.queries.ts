import { useInfiniteQuery } from '@tanstack/react-query'
import { listChanges } from '../../api/generated/staff.ts'

const PAGE = 50

export function useChanges() {
  return useInfiniteQuery({
    queryKey: ['changes'],
    queryFn: ({ pageParam, signal }) =>
      listChanges({ limit: PAGE, ...(pageParam && { before: pageParam }) }, { signal }),
    initialPageParam: null as number | null,
    // The log doesn't say whether there is more. A page that isn't full is the last.
    getNextPageParam: ({ data }) => (data.length === PAGE ? data.at(-1)?.id : undefined),
    select: ({ pages }) => pages.flatMap((page) => page.data),
    // Other pages change what this one shows.
    staleTime: 0,
  })
}
