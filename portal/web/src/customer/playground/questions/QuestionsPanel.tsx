import { useState } from 'react'
import { Area } from '../../../shared/ui/Area.view.tsx'
import { Form } from '../../../shared/ui/Form.view.tsx'
import type { PanelProps } from '../playground.types.ts'
import { Ended } from '../run/Ended.tsx'
import { Editor } from './Editor.view.tsx'
import { JudgedList } from './Judged.view.tsx'
import {
  added,
  answered,
  changed,
  decisionRequest,
  EXAMPLE,
  FIRST,
  mistakeIn,
  questionsOf,
  systemOneRequest,
} from './questions.model.ts'
import { useQuestions } from './questions.queries.ts'

const REQUESTS = { decisions: decisionRequest, systemone: systemOneRequest } as const

export function QuestionsPanel({
  tool,
  offer,
  api,
}: PanelProps & { api: 'decisions' | 'systemone' }) {
  const run = useQuestions(api)
  const [drafts, setDrafts] = useState(FIRST)
  const [mistake, setMistake] = useState<string | null>(null)
  const { sent, found } = run
  const ask = ({ text }: { text: string }) => {
    const questions = questionsOf(drafts)
    const wrong = mistakeIn(questions)
    setMistake(wrong)
    if (offer && !wrong) run.start({ model: offer.model, text, questions })
  }
  return (
    <>
      <Form
        fields={['text']}
        submit="Ask"
        busy={run.busy}
        problem={mistake ?? run.problem}
        onSubmit={ask}
        onStop={run.stop}
      >
        <Area label="Text to ask about" name="text" required defaultValue={EXAMPLE} />
        <Editor
          drafts={drafts}
          onChange={(id, change) => setDrafts(changed(drafts, id, change))}
          onAdd={() => setDrafts(added(drafts))}
          onRemove={(id) => setDrafts(drafts.filter((draft) => draft.id !== id))}
        />
      </Form>
      {sent && found && (
        <section className="answer" aria-label="Answers" aria-live="polite">
          <JudgedList answers={answered(found, sent.questions)} />
        </section>
      )}
      <Ended tool={tool} run={run} request={sent && REQUESTS[api](sent)} />
    </>
  )
}
