import type { OpenAI } from 'openai'
import { roughly } from '../../../shared/money/money.model.ts'
import type { Offer } from '../playground.types.ts'
import type { CheckedProps, FiguresProps, LikenessProps } from './texts.types.ts'

/** The lines that have something on them. */
export function linesOf(text: string): string[] {
  return text
    .split('\n')
    .map((line) => line.trim())
    .filter((line) => line !== '')
}

function likeness(one: number[], other: number[]): number {
  const dot = (a: number[], b: number[]) => a.reduce((sum, x, i) => sum + x * (b[i] ?? 0), 0)
  return dot(one, other) / Math.sqrt(dot(one, one) * dot(other, other)) || 0
}

/** How alike each two texts are, the most alike first. */
export function likenessOf(
  texts: readonly string[],
  found: OpenAI.CreateEmbeddingResponse,
): LikenessProps {
  const meanings = found.data.toSorted((a, b) => a.index - b.index).map((one) => one.embedding)
  const pairs = texts.flatMap((one, i) =>
    texts.slice(i + 1).map((other, j) => ({
      key: `${i}-${i + 1 + j}`,
      one,
      other,
      share: likeness(meanings[i] ?? [], meanings[i + 1 + j] ?? []),
    })),
  )
  return {
    size: (meanings[0]?.length ?? 0).toLocaleString(),
    pairs: pairs.toSorted((a, b) => b.share - a.share),
  }
}

/** `self-harm/intent` in words. */
function named(category: string): string {
  const words = category.replaceAll(/[-_]/g, ' ').replace('/', ': ')
  return words.charAt(0).toUpperCase() + words.slice(1)
}

export function checkedOf(found: OpenAI.ModerationCreateResponse): CheckedProps {
  const [result] = found.results
  const flags = Object.entries(result?.categories ?? {})
  const scores = new Map(Object.entries(result?.category_scores ?? {}))
  return {
    verdict: result?.flagged ? 'The model found harmful content' : 'Nothing harmful was found',
    categories: flags
      .map(([name, flagged]) => ({ name: named(name), flagged, share: scores.get(name) ?? 0 }))
      .toSorted((a, b) => b.share - a.share),
  }
}

/** A conversation from lines that take turns, beginning with the person. */
export function turnsOf(text: string): OpenAI.Responses.EasyInputMessage[] {
  return linesOf(text).map((content, place) => ({
    role: place % 2 === 0 ? 'user' : 'assistant',
    content,
  }))
}

export function compactedOf({ usage }: OpenAI.Responses.CompactedResponse): FiguresProps {
  const { input_tokens: before, output_tokens: after } = usage
  return {
    figures: [
      { name: 'Tokens before', value: before.toLocaleString() },
      { name: 'Tokens after', value: after.toLocaleString() },
    ],
  }
}

/** The number of tokens, and what it costs to send them. The charge itself is worked out exactly. */
export function countOf(tokens: number, { input, currency }: Offer): FiguresProps {
  const count = { name: 'Tokens', value: tokens.toLocaleString() }
  if (input === null) return { figures: [count] }
  const cost = ((tokens * Number(input)) / 1_000_000).toFixed(12)
  return { figures: [count, { name: 'Sending it costs about', value: roughly(cost, currency) }] }
}
