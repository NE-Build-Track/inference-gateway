import type { Anthropic } from '@anthropic-ai/sdk'
import type { OpenAI } from 'openai'
import { answerTo, anthropic, openai, partsOf } from '../../../api/sdks.ts'
import { Checked, Continued, Figures, Likeness } from './Answers.view.tsx'
import { checkedOf, compactedOf, countOf, likenessOf, linesOf, turnsOf } from './texts.model.ts'
import type { TextTool } from './texts.types.ts'

export const COMPLETIONS: TextTool<OpenAI.CompletionCreateParamsStreaming, string> = {
  form: {
    label: 'Start of the text',
    example: 'Once upon a time, in a harbour town,',
    limited: true,
    submit: 'Go on with it',
  },
  requestOf: ({ text, most }, model) => ({
    model,
    prompt: text,
    max_tokens: Number(most),
    stream: true,
  }),
  ask: async (request, { signal, began, show }) => {
    const { completions } = await openai()
    const parts = await answerTo(completions.create(request, { signal }), began)
    return partsOf<OpenAI.Completion, string>(
      parts,
      '',
      (text, part) => text + (part.choices[0]?.text ?? ''),
      show,
    )
  },
  show: (text, { prompt }) => <Continued start={String(prompt)} text={text} />,
}

export const EMBEDDINGS: TextTool<
  OpenAI.EmbeddingCreateParams & { input: string[] },
  OpenAI.CreateEmbeddingResponse
> = {
  form: {
    label: 'Texts, one on each line',
    example: 'The ship left the harbour\nA boat sailed out to sea\nI had toast for breakfast',
    submit: 'Compare them',
  },
  requestOf: ({ text }, model) => ({ model, input: linesOf(text) }),
  ask: async (request, { signal, began }) =>
    answerTo((await openai()).embeddings.create(request, { signal }), began),
  show: (found, { input }) => <Likeness {...likenessOf(input, found)} />,
}

export const MODERATION: TextTool<OpenAI.ModerationCreateParams, OpenAI.ModerationCreateResponse> =
  {
    form: {
      label: 'Text to check',
      example: 'The parcel arrived damaged, and I am not happy about it.',
      submit: 'Check it',
    },
    requestOf: ({ text }, model) => ({ model, input: text }),
    ask: async (request, { signal, began }) =>
      answerTo((await openai()).moderations.create(request, { signal }), began),
    show: (found) => <Checked {...checkedOf(found)} />,
  }

export const COMPACTION: TextTool<
  OpenAI.Responses.ResponseCompactParams,
  OpenAI.Responses.CompactedResponse
> = {
  form: {
    label: 'Conversation, with a message on each line',
    hint: "The first is yours, the second is the model's, and so on.",
    example:
      'When does the ferry leave?\nAt nine, noon and four.\nAnd on Sundays?\nOnly at noon on Sundays.',
    submit: 'Make it shorter',
  },
  requestOf: ({ text }, model) => ({ model, input: turnsOf(text) }),
  ask: async (request, { signal, began }) =>
    answerTo((await openai()).responses.compact(request, { signal }), began),
  show: (found) => <Figures {...compactedOf(found)} />,
}

const COUNTED = {
  label: 'Text to count',
  example: 'How many tokens are in this sentence?',
  submit: 'Count its tokens',
}

export const RESPONSES_COUNT: TextTool<OpenAI.Responses.InputTokenCountParams, number> = {
  form: COUNTED,
  requestOf: ({ text }, model) => ({ model, input: text }),
  ask: async (request, { signal, began }) => {
    const { responses } = await openai()
    const found = await answerTo(responses.inputTokens.count(request, { signal }), began)
    return found.input_tokens
  },
  show: (tokens, _, offer) => <Figures {...countOf(tokens, offer)} />,
}

export const MESSAGES_COUNT: TextTool<Anthropic.MessageCountTokensParams, number> = {
  form: COUNTED,
  requestOf: ({ text }, model) => ({ model, messages: [{ role: 'user', content: text }] }),
  ask: async (request, { signal, began }) => {
    const { messages } = await anthropic()
    return (await answerTo(messages.countTokens(request, { signal }), began)).input_tokens
  },
  show: (tokens, _, offer) => <Figures {...countOf(tokens, offer)} />,
}
