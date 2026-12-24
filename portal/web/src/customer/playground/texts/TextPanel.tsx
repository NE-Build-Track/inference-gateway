import type { PanelProps } from '../playground.types.ts'
import { Ended } from '../run/Ended.tsx'
import { useRun } from '../run/run.queries.ts'
import { TextForm } from './TextForm.view.tsx'
import type { TextTool } from './texts.types.ts'

export type TextPanelProps<Request extends object, Found> = PanelProps & {
  of: TextTool<Request, Found>
}

/** Tries an endpoint that takes a text. */
export function TextPanel<Request extends object, Found>(props: TextPanelProps<Request, Found>) {
  const { tool, offer, of } = props
  const run = useRun(of.ask)
  return (
    <>
      <TextForm
        label={of.label}
        example={of.example}
        limited={of.limited ?? false}
        submit={of.submit}
        {...(of.hint ? { hint: of.hint } : {})}
        busy={run.busy}
        problem={run.problem}
        onSubmit={(values) => offer && run.start(of.requestOf(values, offer.model))}
        onStop={run.stop}
      />
      {run.sent && run.found !== null && offer && (
        <section className="answer" aria-label="Answer" aria-live="polite" aria-busy={run.busy}>
          {of.show(run.found, run.sent, offer)}
        </section>
      )}
      <Ended tool={tool} run={run} request={run.sent} />
    </>
  )
}
