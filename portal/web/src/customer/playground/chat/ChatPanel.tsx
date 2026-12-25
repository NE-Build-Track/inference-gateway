import type { PanelProps } from '../playground.types.ts'
import { Ended } from '../run/Ended.tsx'
import { ChatForm } from './ChatForm.view.tsx'
import { noteOn, REQUESTS, saidIn, shownOf, talkOf } from './chat.model.ts'
import { useTalk } from './chat.queries.ts'
import type { TalkApi } from './chat.types.ts'
import { Transcript } from './Transcript.view.tsx'

export function ChatPanel({ tool, offer, api }: PanelProps & { api: TalkApi }) {
  const run = useTalk()
  const { sent, found, busy, problem } = run
  return (
    <>
      {sent && (
        <Transcript
          turns={shownOf(sent, found)}
          busy={busy}
          note={busy || problem ? null : noteOn(found, run.stopped)}
          problem={problem}
          onRetry={() => run.start(sent)}
        />
      )}
      <Ended tool={tool} run={run} request={sent && REQUESTS[api](sent)} />
      <ChatForm
        busy={busy}
        started={sent !== null}
        temperature={api !== 'messages'}
        onSend={(values) =>
          offer &&
          values.message &&
          run.start(talkOf(api, offer.model, saidIn(sent, found), values))
        }
        onStop={run.stop}
        onClear={run.clear}
      />
    </>
  )
}
