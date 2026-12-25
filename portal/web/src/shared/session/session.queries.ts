import {
  MutationCache,
  QueryCache,
  QueryClient,
  useMutation,
  useQuery,
  useQueryClient,
} from '@tanstack/react-query'
import {
  askForCode,
  readSession,
  type SignedIn,
  signIn,
  signOut,
} from '../../api/generated/session.ts'
import { ApiError } from '../../api/request.ts'

const SESSION = ['session']

function isSignedOut(error: unknown): boolean {
  return error instanceof ApiError && error.status === 401
}

/** Any call can learn that access has ended. The page then asks the person to sign in again. */
export function createClient(): QueryClient {
  const onError = (error: unknown) => {
    if (isSignedOut(error)) client.setQueryData(SESSION, null)
  }
  const client: QueryClient = new QueryClient({
    queryCache: new QueryCache({ onError }),
    mutationCache: new MutationCache({ onError }),
    defaultOptions: {
      queries: {
        staleTime: 10_000,
        // A refusal will be the same next time. A gateway that is restarting won't.
        retry: (count, error) =>
          count < 2 && !(error instanceof ApiError && error.status >= 400 && error.status < 500),
      },
    },
  })
  return client
}

/** Who is signed in, or null. */
export function useSession() {
  return useQuery({
    queryKey: SESSION,
    queryFn: ({ signal }) =>
      readSession({ signal }).catch((error: unknown): SignedIn | null => {
        if (isSignedOut(error)) return null
        throw error
      }),
  })
}

export function useAskForCode() {
  return useMutation({ mutationFn: (email: string) => askForCode({ email }) })
}

export function useSignIn() {
  const client = useQueryClient()
  return useMutation({
    mutationFn: (code: string) => signIn({ code }),
    onSuccess: (person) => client.setQueryData(SESSION, person),
  })
}

export function useSignOut() {
  const client = useQueryClient()
  return useMutation({
    mutationFn: () => signOut(),
    onSuccess: () => {
      // Nothing of this person may be left for the next one at this computer.
      client.removeQueries({ predicate: (query) => query.queryKey[0] !== SESSION[0] })
      client.setQueryData(SESSION, null)
    },
  })
}
