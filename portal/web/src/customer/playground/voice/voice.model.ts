import type {
  RealtimeErrorEvent,
  RealtimeServerEvent,
  RealtimeSessionCreateRequest,
} from 'openai/resources/realtime/realtime'
import { roughly } from '../../../shared/money/money.model.ts'
import type { Turn } from '../chat/chat.types.ts'
import type { CallRequest, Conversation, Line } from './voice.types.ts'

/** OpenAI's own rate for sound: 24,000 samples a second, each of 16 bits. */
export const RATE = 24_000
const PIECE = RATE / 10

/** The middle of a stretch of sound. Its ends may lie within a sample. */
function average(samples: Float32Array, from: number, to: number): number {
  let sum = 0
  for (let at = Math.floor(from); at < to; at += 1) {
    sum += (samples[at] ?? 0) * (Math.min(at + 1, to) - Math.max(at, from))
  }
  return sum / (to - from)
}

/**
 * Turns what a microphone gives, at any rate, into the form that the model hears, and sends it on in
 * tenths of a second.
 */
export function packer(rate: number, send: (sound: string) => void): (heard: Float32Array) => void {
  const step = rate / RATE
  let rest = new Float32Array()
  let from = 0
  let piece: number[] = []
  return (heard) => {
    const samples = new Float32Array(rest.length + heard.length)
    samples.set(rest)
    samples.set(heard, rest.length)
    for (; from + step <= samples.length; from += step) {
      piece.push(average(samples, from, from + step))
      if (piece.length < PIECE) continue
      send(packed(piece))
      piece = []
    }
    const used = Math.min(Math.floor(from), samples.length)
    rest = samples.slice(used)
    from -= used
  }
}

/** Samples from -1 to 1 as 16-bit numbers, in base64. */
export function packed(samples: readonly number[]): string {
  const numbers = Int16Array.from(samples, (one) => Math.max(-1, Math.min(1, one)) * 32_767)
  const bytes = new Uint8Array(numbers.buffer)
  return btoa(Array.from(bytes, (byte) => String.fromCharCode(byte)).join(''))
}

export function unpacked(sound: string): Float32Array<ArrayBuffer> {
  const bytes = Uint8Array.from(atob(sound), (letter) => letter.charCodeAt(0))
  const numbers = new Int16Array(bytes.buffer, 0, Math.floor(bytes.length / 2))
  return Float32Array.from(numbers, (one) => one / 32_768)
}

export function sessionOf({ instructions, voice }: CallRequest): RealtimeSessionCreateRequest {
  return {
    type: 'realtime',
    ...(instructions && { instructions }),
    ...(voice && { audio: { output: { voice } } }),
  }
}

/** Marks what the page sends of its own accord. If it comes too late, nobody needs to know. */
export const ASIDE = { event_id: 'aside' }

export const NOTHING_SAID: Conversation = { lines: [], state: 'connecting', note: null }

function written(lines: readonly Line[], line: Line): readonly Line[] {
  const known = lines.some(({ id }) => id === line.id)
  return known ? lines.map((one) => (one.id === line.id ? line : one)) : [...lines, line]
}

const FAILED = "The model had a problem and couldn't answer. Try again, or hang up and call later."

/**
 * What went wrong, for the person in the call. A message about a request says what to change. Any other
 * is the model's own trouble, in words for whoever runs it.
 */
function trouble({ type, message }: RealtimeErrorEvent['error']): string {
  return type === 'invalid_request_error' || type === 'insufficient_quota' ? message : FAILED
}

/** The conversation after an event. What a person said gets its place before its words are known. */
export function after(so: Conversation, event: RealtimeServerEvent): Conversation {
  switch (event.type) {
    case 'session.created':
      return { ...so, state: 'listening' }
    case 'input_audio_buffer.speech_started': {
      const line: Line = { id: event.item_id, role: 'user', text: '' }
      return { ...so, state: 'hearing', lines: written(so.lines, line) }
    }
    case 'input_audio_buffer.speech_stopped':
    case 'response.done':
      return { ...so, state: 'listening' }
    case 'conversation.item.input_audio_transcription.completed': {
      const line: Line = { id: event.item_id, role: 'user', text: event.transcript }
      return { ...so, lines: written(so.lines, line) }
    }
    case 'response.created':
      return { ...so, state: 'answering', note: null }
    case 'response.output_audio_transcript.delta':
    case 'response.output_text.delta': {
      const text = so.lines.find(({ id }) => id === event.item_id)?.text ?? ''
      const line: Line = { id: event.item_id, role: 'assistant', text: text + event.delta }
      return { ...so, lines: written(so.lines, line) }
    }
    case 'error':
      return event.error.event_id === ASIDE.event_id ? so : { ...so, note: trouble(event.error) }
    default:
      return so
  }
}

export function turnsOf({ lines }: Conversation): Turn[] {
  return lines.map(({ role, text }) => ({ role, text: text || '…' }))
}

const ENDINGS: Record<string, string> = {
  session_expired: 'The call ended, because it was as long as one may be.',
  credit_balance_exhausted: 'The call ended, because your balance is used up.',
  session_lost: 'The call was lost. The time until then is charged.',
}

/** Why a call ended that nobody here hung up. */
export function endingOf(code: number, reason: string): string {
  if (code === 1000) return 'The model hung up.'
  return ENDINGS[reason] ?? 'The call broke off. The time until then is charged.'
}

export const STATES: Record<Conversation['state'], string> = {
  connecting: 'Calling',
  listening: 'Listening',
  hearing: 'Hearing you',
  answering: 'Answering',
}

/** Such as 1:05. */
export function clock(seconds: number): string {
  return `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, '0')}`
}

/** What a call costs so far. A second that has begun counts, as it does for the gateway. */
export function costOf(seconds: number, minute: string | null, currency: string): string | null {
  if (minute === null || Number(minute) === 0) return null
  return roughly(((Number(minute) * (seconds + 1)) / 60).toFixed(12), currency)
}
