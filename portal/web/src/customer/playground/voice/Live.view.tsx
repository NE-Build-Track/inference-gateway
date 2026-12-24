import { Area } from '../../../shared/ui/Area.view.tsx'
import { Form } from '../../../shared/ui/Form.view.tsx'
import type { LiveProps } from './voice.types.ts'

const FIELDS = ['message'] as const

/** A call: how it goes, what it costs, and the ways to speak or to end it. */
export function Live(props: LiveProps) {
  return (
    <section className="live" aria-label="Call">
      <header>
        <p className="receipt">
          <strong role="status">{props.muted ? 'Your microphone is off' : props.state}</strong>
          <span>{props.time}</span>
          {props.cost && <span>About {props.cost} so far</span>}
        </p>
        <div className="actions">
          {props.open && props.microphone && (
            <button type="button" className="second" onClick={props.onMute}>
              {props.muted ? 'Microphone on' : 'Microphone off'}
            </button>
          )}
          <button type="button" onClick={props.onHangUp}>
            Hang up
          </button>
        </div>
      </header>
      {props.open && (
        <Form
          fields={FIELDS}
          clears="message"
          submit="Say it"
          busy={false}
          problem={null}
          onSubmit={props.onSay}
        >
          <Area label="Or type what you want to say" name="message" sends />
        </Form>
      )}
    </section>
  )
}
