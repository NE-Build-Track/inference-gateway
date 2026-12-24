import type { TranscriptProps, Turn } from './chat.types.ts'
import { Markdown } from './Markdown.view.tsx'

function Said({ turn, busy }: { turn: Turn; busy: boolean }) {
  if (turn.role === 'user') return <p className="mine">{turn.text}</p>
  return (
    <>
      {turn.thinking && (
        <details>
          <summary>{busy && !turn.text ? 'Thinking now' : 'Thinking'}</summary>
          <p className="kept">{turn.thinking}</p>
        </details>
      )}
      <Markdown text={turn.text} />
    </>
  )
}

/** A conversation. A screen reader hears an answer once it is complete. */
export function Transcript({ turns, busy, note, problem, onRetry }: TranscriptProps) {
  const last = turns.length - 1
  const waiting = busy && turns[last]?.role === 'user'
  return (
    <section className="conversation" aria-label="Conversation" aria-live="polite" aria-busy={busy}>
      <ol className="turns">
        {turns.map((turn, place) => (
          // biome-ignore lint/suspicious/noArrayIndexKey: turns are only added at the end.
          <li key={place} className={turn.role}>
            <h2>{turn.role === 'user' ? 'You' : 'Model'}</h2>
            <Said turn={turn} busy={busy && place === last} />
          </li>
        ))}
      </ol>
      {waiting && <p className="loading">Waiting for the model</p>}
      {note && <p className="hint">{note}</p>}
      {problem && (
        <div className="notice">
          <p role="alert" className="problem">
            {problem}
          </p>
          <button type="button" className="second" onClick={onRetry}>
            Send it again
          </button>
        </div>
      )}
    </section>
  )
}
