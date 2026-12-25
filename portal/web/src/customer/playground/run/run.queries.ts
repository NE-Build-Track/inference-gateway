import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useRef, useState } from 'react'
import { type CustomerRequest, customerRequests } from '../../../api/generated/customer.ts'
import type { Ask, Run } from './run.types.ts'

type Part<Found> = { found: Found | null; requestId: string | null; stopped: boolean }
const NOTHING = { found: null, requestId: null, stopped: false }

/** Makes one request at a time with an SDK, and shows its answer as it arrives. */
export function useRun<Params, Found>(ask: Ask<Params, Found>): Run<Params, Found> {
  const making = useRef<AbortController>(null)
  const [part, setPart] = useState<Part<Found>>(NOTHING)
  const run = useMutation({
    mutationFn: async (params: Params) => {
      const controller = new AbortController()
      making.current = controller
      const change = (more: Partial<Part<Found>>) => {
        if (making.current === controller) setPart((so) => ({ ...so, ...more }))
      }
      setPart(NOTHING)
      const started = performance.now()
      const passed = () => (performance.now() - started) / 1000
      try {
        const found = await ask(params, {
          signal: controller.signal,
          show: (sofar) => change({ found: sofar }),
          began: (requestId) => change({ requestId }),
        })
        // An SDK ends a stopped stream as if it were complete.
        change({ found, stopped: controller.signal.aborted })
      } catch (failure) {
        if (!controller.signal.aborted) throw failure
        change({ stopped: true })
      }
      return passed()
    },
  })
  // Whoever leaves the page stops paying for the rest of the answer.
  useEffect(() => () => making.current?.abort(), [])
  return {
    start: (params) => run.mutate(params),
    stop: () => making.current?.abort(),
    clear: () => {
      run.reset()
      setPart(NOTHING)
    },
    busy: run.isPending,
    sent: run.variables ?? null,
    problem: run.error?.message ?? null,
    seconds: run.data ?? 0,
    found: part.found,
    stopped: part.stopped,
    requestId: run.isSuccess ? part.requestId : null,
  }
}

type Charge = { record: CustomerRequest | null; tries: number }
const goesOn = ({ record, tries }: Charge) => record === null && tries < 12

/** What a request used and cost. The gateway knows it a moment after the answer has ended. */
export function useCharge(requestId: string | null) {
  const client = useQueryClient()
  const queryKey = ['charge', requestId]
  const { data, error } = useQuery({
    queryKey,
    enabled: requestId !== null,
    queryFn: async ({ signal }): Promise<Charge> => {
      const start_time = Math.floor(Date.now() / 1000) - 3600
      const page = await customerRequests({ start_time, order: 'desc', limit: 50 }, { signal })
      const tries = (client.getQueryData<Charge>(queryKey)?.tries ?? 0) + 1
      const found = page.data.find(({ id }) => id === requestId)
      if (!found || found.billing_status === 'pending') return { record: null, tries }
      await client.invalidateQueries({ queryKey: ['account'] })
      return { record: found, tries }
    },
    refetchInterval: ({ state }) =>
      state.status === 'success' && state.data && goesOn(state.data) ? 400 : false,
    staleTime: Number.POSITIVE_INFINITY,
  })
  const waiting = requestId !== null && !error && (!data || goesOn(data))
  return { record: data?.record ?? null, waiting }
}
