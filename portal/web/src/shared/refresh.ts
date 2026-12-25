import { useQueryClient } from '@tanstack/react-query'

/**
 * What to do once a change is over: ask again for everything whose key starts with one of these.
 * A failure asks too, because the change may have gone through. But only a success waits for the
 * answers, so that a problem is shown at once.
 */
export function useRefresh(...keys: string[]) {
  const client = useQueryClient()
  return (_: unknown, error: Error | null) => {
    const refreshed = Promise.all(keys.map((key) => client.invalidateQueries({ queryKey: [key] })))
    return error ? undefined : refreshed
  }
}
