import { Transcript } from '../chat/Transcript.view.tsx'
import type { PanelProps } from '../playground.types.ts'
import { Ended } from '../run/Ended.tsx'
import { LiveCall } from './LiveCall.tsx'
import { VoiceForm } from './VoiceForm.view.tsx'
import { sessionOf, turnsOf } from './voice.model.ts'
import { useCall } from './voice.queries.ts'

/** Tries a conversation out loud. */
export function VoicePanel({ tool, offer }: PanelProps) {
  const call = useCall()
  const { sent, found, busy } = call
  const state = found?.state ?? 'connecting'
  return (
    <>
      {found && (found.lines.length > 0 || (found.note && !call.problem)) && (
        <Transcript turns={turnsOf(found)} busy={false} note={found.note} problem={null} />
      )}
      {busy && offer ? (
        // The clock starts again once the call is open.
        <LiveCall key={state === 'connecting' ? 'calling' : 'open'} {...{ call, state, offer }} />
      ) : (
        <VoiceForm
          last={sent}
          busy={busy}
          problem={call.problem}
          onStop={call.stop}
          onSubmit={(values) =>
            offer &&
            call.start({ ...values, model: offer.model, microphone: values.microphone === 'on' })
          }
        />
      )}
      {/* Hanging up is how a call ends, so nothing was stopped. */}
      <Ended
        tool={tool}
        run={{ ...call, stopped: false }}
        request={sent && { model: sent.model, session: sessionOf(sent) }}
      />
    </>
  )
}
