import type { Anthropic } from '@anthropic-ai/sdk'
import type { ModelCard } from '@typesafe-ai/sdk'
import type { OpenAI } from 'openai'
import type { Listed } from './models.types.ts'

/** A day in the reader's own words. The gateway says 1970 for one that it doesn't know. */
function dayOf(date: string): string | null {
  const day = new Date(date)
  if (Number.isNaN(day.getTime()) || day.getTime() === 0) return null
  return day.toLocaleDateString(undefined, { dateStyle: 'medium', timeZone: 'UTC' })
}

export const fromOpenai = (found: OpenAI.Model): Listed => ({
  name: found.id,
  about: `Owned by ${found.owned_by}`,
  released: null,
})

export const fromAnthropic = (found: Anthropic.ModelInfo): Listed => ({
  name: found.id,
  about: found.display_name,
  released: dayOf(found.created_at),
})

export const fromTypesafe = (found: ModelCard): Listed => ({
  name: found.name,
  about: found.description,
  released: dayOf(found.release_date),
})
