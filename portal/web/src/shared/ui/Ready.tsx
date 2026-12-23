import type { UseQueryResult } from '@tanstack/react-query'
import type { ReactNode } from 'react'
import { Loading, Problem } from './Status.view.tsx'

export type ReadyProps<Data> = {
  query: Pick<UseQueryResult<Data>, 'data' | 'error' | 'refetch'>
  children: (data: Data) => ReactNode
}

/** Shows what a query found. If it can't be brought up to date, that is said above the old answer. */
export function Ready<Data>({ query, children }: ReadyProps<Data>) {
  return (
    <>
      {query.error && <Problem message={query.error.message} onRetry={() => query.refetch()} />}
      {query.data !== undefined && children(query.data)}
      {query.data === undefined && !query.error && <Loading />}
    </>
  )
}
