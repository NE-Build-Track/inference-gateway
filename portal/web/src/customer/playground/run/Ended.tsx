import { Code } from '../code/Code.view.tsx'
import { samplesOf } from '../code/code.model.ts'
import { useApiUrl } from '../playground.queries.ts'
import type { Tool } from '../playground.types.ts'
import { Receipt } from './Receipt.view.tsx'
import { receiptOf } from './run.model.ts'
import { useCharge } from './run.queries.ts'
import type { Run } from './run.types.ts'

export type EndedProps = {
  tool: Tool
  run: Pick<Run<never, unknown>, 'busy' | 'problem' | 'requestId' | 'seconds' | 'stopped'>
  /** What the SDK was given, or null before the first request. */
  request: object | null
}

/** Below an answer: what it took, and the same request as code. */
export function Ended({ tool, run, request }: EndedProps) {
  const charge = useCharge(run.requestId)
  const url = useApiUrl()
  if (!request) return null
  const record = tool.endpoint === null ? 'free' : charge.record
  const receipt = receiptOf(run.seconds, record, charge.waiting)
  return (
    <>
      {!run.busy && !run.problem && <Receipt {...receipt} stopped={run.stopped} />}
      {url.data && <Code samples={samplesOf(tool, request, url.data)} />}
    </>
  )
}
