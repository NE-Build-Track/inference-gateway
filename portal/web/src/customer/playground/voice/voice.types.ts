import type { RealtimeSessionCreateRequest } from 'openai/resources/realtime/realtime'
import type { Turn } from '../chat/chat.types.ts'
import type { FormState, Run } from '../run/run.types.ts'

export type CallRequest = {
  model: string
  instructions: string
  /** Empty for the model's own. */
  voice: string
  microphone: boolean
}

/** What the SDK is given for a call. */
export type SessionRequest = { model: string; session: RealtimeSessionCreateRequest }

export type Line = Turn & { id: string }

/** A conversation out loud, as far as it has come. */
export type Conversation = {
  lines: readonly Line[]
  state: 'connecting' | 'listening' | 'hearing' | 'answering'
  /** Said by the gateway or the model's runner, or why the call ended. */
  note: string | null
}

/** What a person can do while a call is open. */
export type Handset = {
  say: (text: string) => void
  mute: (muted: boolean) => void
}

export type Call = Run<CallRequest, Conversation> & Handset

export type VoiceValues = Record<'instructions' | 'voice' | 'microphone', string>
export type VoiceFormProps = FormState<VoiceValues> & {
  /** The settings of the last call. */
  last: CallRequest | null
}

export type LiveProps = {
  /** Not set while it is being connected. */
  open: boolean
  state: string
  time: string
  /** What it costs so far. */
  cost: string | null
  microphone: boolean
  muted: boolean
  onMute: () => void
  onHangUp: () => void
  onSay: (values: { message: string }) => void
}
