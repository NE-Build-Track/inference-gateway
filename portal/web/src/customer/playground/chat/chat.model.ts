import type { Anthropic } from '@anthropic-ai/sdk'
import type { OpenAI } from 'openai'
import { ApiError } from '../../../api/request.ts'
import type { ChatField, Reply, Talk, TalkApi, Turn } from './chat.types.ts'

export const EMPTY: Reply = { text: '', thinking: '', cut: false }

/** What has been said. A message that got no answer isn't part of it. */
export function saidIn(sent: Talk | null, reply: Reply | null): Turn[] {
  if (!sent) return []
  if (!reply?.text) return sent.turns.slice(0, -1)
  return [...sent.turns, { role: 'assistant', text: reply.text, thinking: reply.thinking }]
}

/** The same, with what is being said now. */
export function shownOf(sent: Talk | null, reply: Reply | null): Turn[] {
  if (!sent || !reply) return sent?.turns ?? []
  return [...sent.turns, { role: 'assistant', text: reply.text, thinking: reply.thinking }]
}

export function talkOf(
  api: TalkApi,
  model: string,
  said: Turn[],
  values: Record<ChatField, string>,
): Talk {
  return {
    api,
    model,
    turns: [...said, { role: 'user', text: values.message }],
    instructions: values.instructions,
    most: Number(values.most),
    temperature: values.temperature === '' ? null : Number(values.temperature),
    stream: values.stream !== '',
  }
}

const messagesOf = (talk: Talk) => talk.turns.map(({ role, text }) => ({ role, content: text }))
const warmth = ({ temperature }: Talk) => (temperature === null ? {} : { temperature })
const streaming = ({ stream }: Talk) => (stream ? { stream } : {})

export function chatRequest(talk: Talk): OpenAI.ChatCompletionCreateParams {
  const { model, instructions, most } = talk
  const first = instructions ? [{ role: 'system' as const, content: instructions }] : []
  return {
    model,
    messages: [...first, ...messagesOf(talk)],
    max_completion_tokens: most,
    ...warmth(talk),
    ...streaming(talk),
  }
}

export function responsesRequest(talk: Talk): OpenAI.Responses.ResponseCreateParams {
  const { model, instructions, most } = talk
  return {
    model,
    ...(instructions ? { instructions } : {}),
    input: messagesOf(talk),
    max_output_tokens: most,
    ...warmth(talk),
    ...streaming(talk),
  }
}

export function messagesRequest(talk: Talk): Anthropic.MessageCreateParams {
  const { model, instructions: system, most } = talk
  return {
    model,
    ...(system ? { system } : {}),
    messages: messagesOf(talk),
    max_tokens: most,
    ...streaming(talk),
  }
}

export const REQUESTS = {
  chat: chatRequest,
  responses: responsesRequest,
  messages: messagesRequest,
} as const

const more = (reply: Reply, text = '', thinking = ''): Reply => ({
  ...reply,
  text: reply.text + text,
  thinking: reply.thinking + thinking,
})
const cutIf = (reply: Reply, cut: boolean): Reply => (cut ? { ...reply, cut } : reply)

/** Models that think out loud do so here, which OpenAI's own types don't mention. */
type Thinking = { reasoning_content?: string | null }

export function chatReply(whole: OpenAI.ChatCompletion): Reply {
  const [choice] = whole.choices
  const message = choice?.message as (OpenAI.ChatCompletionMessage & Thinking) | undefined
  const reply = more(
    EMPTY,
    message?.content ?? message?.refusal ?? '',
    message?.reasoning_content ?? '',
  )
  return cutIf(reply, choice?.finish_reason === 'length')
}

export function chatPart(reply: Reply, part: OpenAI.ChatCompletionChunk): Reply {
  const [choice] = part.choices
  const delta = choice?.delta as (OpenAI.ChatCompletionChunk.Choice.Delta & Thinking) | undefined
  const next = more(reply, delta?.content ?? delta?.refusal ?? '', delta?.reasoning_content ?? '')
  return cutIf(next, choice?.finish_reason === 'length')
}

export function responsesReply(whole: OpenAI.Responses.Response): Reply {
  const thinking = whole.output.flatMap((item) =>
    item.type === 'reasoning'
      ? [...item.summary, ...(item.content ?? [])].map(({ text }) => text)
      : [],
  )
  const said = whole.output.flatMap((item) => (item.type === 'message' ? item.content : []))
  const text = said.map((part) => (part.type === 'refusal' ? part.refusal : part.text)).join('')
  return cutIf(more(EMPTY, text, thinking.join('\n\n')), whole.status === 'incomplete')
}

export function responsesPart(reply: Reply, part: OpenAI.Responses.ResponseStreamEvent): Reply {
  switch (part.type) {
    case 'response.output_text.delta':
    case 'response.refusal.delta':
      return more(reply, part.delta)
    case 'response.reasoning_text.delta':
    case 'response.reasoning_summary_text.delta':
      return more(reply, '', part.delta)
    case 'response.incomplete':
      return cutIf(reply, true)
    case 'response.failed':
      throw new ApiError(0, part.response.error?.message ?? 'The model failed')
    case 'error':
      throw new ApiError(0, part.message)
    default:
      return reply
  }
}

export function messagesReply(whole: Anthropic.Message): Reply {
  const reply = whole.content.reduce(
    (so, block) =>
      block.type === 'text'
        ? more(so, block.text)
        : block.type === 'thinking'
          ? more(so, '', block.thinking)
          : so,
    EMPTY,
  )
  return cutIf(reply, whole.stop_reason === 'max_tokens')
}

export function messagesPart(reply: Reply, part: Anthropic.RawMessageStreamEvent): Reply {
  if (part.type === 'message_delta') return cutIf(reply, part.delta.stop_reason === 'max_tokens')
  if (part.type !== 'content_block_delta') return reply
  if (part.delta.type === 'text_delta') return more(reply, part.delta.text)
  return part.delta.type === 'thinking_delta' ? more(reply, '', part.delta.thinking) : reply
}

/** What there is to say about an answer that isn't simply complete. */
export function noteOn(reply: Reply | null, stopped: boolean): string | null {
  if (reply?.cut)
    return 'The answer reached its longest length. You can allow more in the settings.'
  if (stopped || reply === null) return null
  return reply.text ? null : 'The model ended without an answer.'
}
