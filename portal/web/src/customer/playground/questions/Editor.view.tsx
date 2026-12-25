import { Area } from '../../../shared/ui/Area.view.tsx'
import { Field } from '../../../shared/ui/Field.view.tsx'
import { Select } from '../../../shared/ui/Select.view.tsx'
import type { EditorProps, Kind } from './questions.types.ts'

const KINDS = [
  { value: 'yes', label: 'Yes or no' },
  { value: 'choice', label: 'Pick one' },
  { value: 'score', label: 'Score' },
] as const

const OPTIONS: Record<Exclude<Kind, 'yes'>, string> = {
  choice: 'Answers to pick from, one on each line',
  score: 'Levels from the lowest to the highest, one on each line',
}

/** The questions to ask about a text. */
export function Editor({ drafts, onChange, onAdd, onRemove }: EditorProps) {
  return (
    <>
      <ol className="questions">
        {drafts.map((draft, place) => (
          <li key={draft.id}>
            <fieldset>
              <legend>Question {place + 1}</legend>
              <div className="asked">
                <Field
                  label="What to ask"
                  name={`ask-${draft.id}`}
                  required
                  value={draft.ask}
                  onChange={(event) => onChange(draft.id, { ask: event.currentTarget.value })}
                />
                <Select
                  label="Kind of answer"
                  name={`kind-${draft.id}`}
                  value={draft.kind}
                  options={KINDS}
                  onChange={(kind) => onChange(draft.id, { kind: kind as Kind })}
                />
              </div>
              {draft.kind !== 'yes' && (
                <Area
                  label={OPTIONS[draft.kind]}
                  name={`options-${draft.id}`}
                  required
                  value={draft.options}
                  onChange={(event) => onChange(draft.id, { options: event.currentTarget.value })}
                />
              )}
              {drafts.length > 1 && (
                <button type="button" className="quiet" onClick={() => onRemove(draft.id)}>
                  Remove question {place + 1}
                </button>
              )}
            </fieldset>
          </li>
        ))}
      </ol>
      <button type="button" className="quiet" onClick={onAdd}>
        Add a question
      </button>
    </>
  )
}
