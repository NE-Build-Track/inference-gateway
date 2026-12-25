import { answerTo, anthropic, openai, partsOf } from '../../../api/sdks.ts'
import { useRun } from '../run/run.queries.ts'
import type { Ask } from '../run/run.types.ts'
import {
  chatPart,
  chatReply,
  chatRequest,
  EMPTY,
  messagesPart,
  messagesReply,
  messagesRequest,
  responsesPart,
  responsesReply,
  responsesRequest,
} from './chat.model.ts'
import type { Reply, Talk, TalkApi } from './chat.types.ts'

const ASKS: Record<TalkApi, Ask<Talk, Reply>> = {
  chat: async (talk, { signal, began, show }) => {
    const { chat } = await openai()
    const found = await answerTo(chat.completions.create(chatRequest(talk), { signal }), began)
    return 'choices' in found ? chatReply(found) : partsOf(found, EMPTY, chatPart, show)
  },
  responses: async (talk, { signal, began, show }) => {
    const { responses } = await openai()
    const found = await answerTo(responses.create(responsesRequest(talk), { signal }), began)
    return 'output' in found ? responsesReply(found) : partsOf(found, EMPTY, responsesPart, show)
  },
  messages: async (talk, { signal, began, show }) => {
    const { messages } = await anthropic()
    const found = await answerTo(messages.create(messagesRequest(talk), { signal }), began)
    return 'content' in found ? messagesReply(found) : partsOf(found, EMPTY, messagesPart, show)
  },
}

/** Talks with a model through one of the three endpoints for it. */
export function useTalk() {
  return useRun<Talk, Reply>((talk, progress) => ASKS[talk.api](talk, progress))
}
