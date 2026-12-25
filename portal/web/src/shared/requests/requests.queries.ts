import { useInfiniteQuery } from '@tanstack/react-query'

type Asked = { start_time: number; order: 'desc'; limit: number; page?: string }
type Page<Row> = { data: Row[]; has_more: boolean; next_page: string | null }
type Position = { start: number; page: string | null }
export type RequestList<Row> = {
  queryKey: readonly unknown[]
  /** The time to list from, in seconds. */
  start: () => number
  read: (asked: Asked, options: { signal: AbortSignal }) => Promise<Page<Row>>
  staleTime?: number
}

/** Requests, the newest first, 50 at a time. */
export function useRequestList<Row>({ start, read, ...rest }: RequestList<Row>) {
  return useInfiniteQuery({
    ...rest,
    queryFn: async ({ pageParam, signal }) => {
      // Every page must start at the same time, or the gateway refuses to go on.
      const { start: start_time, page } = pageParam ?? { start: start(), page: null }
      const asked = { start_time, order: 'desc' as const, limit: 50, ...(page && { page }) }
      return { ...(await read(asked, { signal })), start: start_time }
    },
    initialPageParam: null as Position | null,
    getNextPageParam: ({ has_more, next_page, start }) =>
      has_more ? { start, page: next_page } : undefined,
    select: ({ pages }) => pages.flatMap((page) => page.data),
  })
}
