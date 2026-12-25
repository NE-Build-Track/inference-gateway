export type TalkApi = 'chat' | 'responses' | 'messages'

/** `thinking` is shown and never sent back. */
export type Turn = { role: 'user' | 'assistant'; text: string; thinking?: string }

export type Talk = {
  api: TalkApi
  model: string
  turns: Turn[]
  instructions: string
  /** The most tokens that the answer may have. */
  most: number
  /** Null leaves it to the model. */
  temperature: number | null
  stream: boolean
}

export type Reply = { text: string; thinking: string; cut: boolean }

export type TranscriptProps = {
  turns: readonly Turn[]
  busy: boolean
  /** Said of the last answer, if there is something to say. */
  note: string | null
  /** Why the last message has no answer. */
  problem: string | null
  onRetry?: () => void
}

export type ChatFormProps = {
  busy: boolean
  /** Set if the SDK still lets a program choose it. */
  temperature: boolean
  started: boolean
  onSend: (values: Record<ChatField, string>) => void
  onStop: () => void
  onClear: () => void
}

export type ChatField = 'message' | 'instructions' | 'most' | 'temperature' | 'stream'
