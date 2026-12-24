import type { ReactNode } from 'react'
import type { PanelProps } from '../playground.types.ts'
import { Ended } from './Ended.tsx'
import { useRun } from './run.queries.ts'
import type { FormState, Trying } from './run.types.ts'

export type TrialProps<Values, Request extends object, Found> = PanelProps & {
  of: Trying<Values, Request, Found>
  form: (state: FormState<Values>) => ReactNode
}

/** A form, the answer below it, and what that took. */
export function Trial<Values, Request extends object, Found>(
  props: TrialProps<Values, Request, Found>,
) {
  const { tool, offer, of, form } = props
  const run = useRun(of.ask)
  return (
    <>
      {form({
        busy: run.busy,
        problem: run.problem,
        onSubmit: (values) => offer && run.start(of.requestOf(values, offer.model)),
        onStop: run.stop,
      })}
      {run.sent && run.found !== null && offer && (
        <section className="answer" aria-label="Answer" aria-live="polite" aria-busy={run.busy}>
          {of.show(run.found, run.sent, offer)}
        </section>
      )}
      <Ended tool={tool} run={run} request={run.sent} />
    </>
  )
}
