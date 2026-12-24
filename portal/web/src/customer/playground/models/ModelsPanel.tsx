import type { PanelProps } from '../playground.types.ts'
import { Ended } from '../run/Ended.tsx'
import { ModelForm, ModelTable } from './Models.view.tsx'
import { useModels } from './models.queries.ts'

export function ModelsPanel({ tool }: PanelProps) {
  const run = useModels(tool.sdk)
  return (
    <>
      <ModelForm
        one={tool.sdk !== 'typesafe'}
        busy={run.busy}
        problem={run.problem}
        onSubmit={({ model }) => run.start(model ? { model } : {})}
      />
      {run.found && (
        <section className="answer" aria-label="Answer" aria-live="polite">
          <ModelTable models={run.found} />
        </section>
      )}
      <Ended tool={tool} run={run} request={run.sent} />
    </>
  )
}
