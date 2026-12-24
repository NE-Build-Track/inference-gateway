import type { SyntheticEvent } from 'react'
import { Area } from '../../../shared/ui/Area.view.tsx'
import { Choice, Field } from '../../../shared/ui/Field.view.tsx'
import { Form } from '../../../shared/ui/Form.view.tsx'
import type { ChatFormProps } from './chat.types.ts'

const FIELDS = ['message', 'instructions', 'most', 'temperature', 'stream'] as const

/** The browser can't point at a wrong value that is folded away. */
function unfold(event: SyntheticEvent<HTMLDetailsElement>) {
  event.currentTarget.open = true
}

export function ChatForm(props: ChatFormProps) {
  return (
    <>
      <Form
        fields={FIELDS}
        clears="message"
        submit="Send"
        busy={props.busy}
        problem={null}
        onSubmit={props.onSend}
        onStop={props.onStop}
      >
        <Area
          label="Message"
          name="message"
          sends
          hint="Enter sends it. Shift and Enter start a new line."
        />
        <details onInvalidCapture={unfold}>
          <summary>Settings</summary>
          <div className="settings">
            <Area label="Instructions for the model" name="instructions" />
            <Field
              label="Longest answer, in tokens"
              name="most"
              type="number"
              min={1}
              required
              defaultValue={2000}
            />
            {props.temperature && (
              <Field
                label="Temperature"
                name="temperature"
                type="number"
                min={0}
                max={2}
                step={0.1}
                optional
                hint="From 0, which is steady, to 2, which is surprising"
              />
            )}
            <Choice
              type="checkbox"
              label="Show the answer as it arrives"
              name="stream"
              defaultChecked
            />
          </div>
        </details>
      </Form>
      {props.started && !props.busy && (
        <button type="button" className="quiet" onClick={props.onClear}>
          Start a new conversation
        </button>
      )}
    </>
  )
}
