import type { RealtimeClientEvent, RealtimeServerEvent } from 'openai/resources/realtime/realtime'
import { ApiError } from '../../../api/request.ts'
import { realtime } from '../../../api/sdks.ts'
import type { Progress } from '../run/run.types.ts'
import { listen, type Microphone, speaker } from './sound.ts'
import { ASIDE, after, endingOf, NOTHING_SAID, sessionOf } from './voice.model.ts'
import type { CallRequest, Conversation, Handset } from './voice.types.ts'

/** A call costs money while nobody speaks, so a forgotten one ends by itself. */
export const QUIET_MINUTES = 2
const FORGOTTEN = `The call ended, because nothing was said for ${QUIET_MINUTES} minutes.`

/** The portal says first which request this is. The rest is OpenAI's own. */
type Told = RealtimeServerEvent | { type: 'playground.started'; request_id: string | null }

/** Holds a call until somebody hangs up, and gives what was said. */
export async function hold(
  request: CallRequest,
  context: AudioContext,
  { signal, show, began }: Progress<Conversation>,
  handOver: (handset: Handset) => void,
): Promise<Conversation> {
  let microphone: Microphone | undefined
  let quiet: ReturnType<typeof setTimeout> | undefined
  let hear = (_sound: string) => {}
  let so = NOTHING_SAID
  const change = (next: Conversation) => {
    so = next
    show(so)
  }
  show(so)
  try {
    // The person is asked for the microphone before the call begins to cost.
    if (request.microphone) microphone = await listen(context, (sound) => hear(sound))
    signal.throwIfAborted()
    const line = await realtime(request.model)
    const { socket } = line
    const ended = Promise.withResolvers<{ code: number; reason: string }>()
    socket.addEventListener('close', ended.resolve)
    // Each is also an event, and the socket closes after one of its own.
    line.on('error', () => {})
    let left = false
    const hangUp = () => {
      left = true
      line.close()
    }
    signal.addEventListener('abort', hangUp)
    if (signal.aborted) hangUp()

    const send = (event: RealtimeClientEvent) => {
      if (socket.readyState === socket.OPEN) line.send(event)
    }
    const voice = speaker(context)
    const hush = () => {
      const heard = voice.hush()
      if (heard) send({ type: 'conversation.item.truncate', ...ASIDE, content_index: 0, ...heard })
    }
    const stillThere = () => {
      clearTimeout(quiet)
      quiet = setTimeout(() => {
        change({ ...so, note: FORGOTTEN })
        hangUp()
      }, QUIET_MINUTES * 60_000)
    }
    line.on('event', (event: Told) => {
      if (event.type === 'playground.started') return began(event.request_id)
      if (event.type === 'session.created') {
        send({ type: 'session.update', session: sessionOf(request) })
        hear = (audio) => send({ type: 'input_audio_buffer.append', audio })
      }
      if (event.type === 'input_audio_buffer.speech_started') hush()
      if (event.type === 'response.output_audio.delta') voice.play(event.item_id, event.delta)
      const next = after(so, event)
      if (next === so) return
      stillThere()
      change(next)
    })
    handOver({
      mute: (muted) => microphone?.mute(muted),
      say: (text) => {
        if (so.state === 'answering') send({ type: 'response.cancel', ...ASIDE })
        hush()
        const content = [{ type: 'input_text' as const, text }]
        send({
          type: 'conversation.item.create',
          item: { type: 'message', role: 'user', content },
        })
        send({ type: 'response.create' })
        stillThere()
        change({ ...so, lines: [...so.lines, { id: crypto.randomUUID(), role: 'user', text }] })
      },
    })

    const { code, reason } = await ended.promise
    if (left) return so
    if (so.state !== 'connecting') return { ...so, note: endingOf(code, reason) }
    throw new ApiError(0, so.note ?? "The call couldn't start. Check your connection")
  } finally {
    clearTimeout(quiet)
    microphone?.stop()
    void context.close()
  }
}
