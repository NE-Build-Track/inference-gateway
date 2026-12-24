import type { PriceForSale, ServedModel } from '../../api/generated/customer.ts'
import { priceText } from '../../shared/prices/prices.model.ts'
import type { Offer, Sdk, Tool, ToolGroup } from './playground.types.ts'

export const SDKS: Record<Sdk, string> = {
  openai: 'OpenAI',
  anthropic: 'Anthropic',
  typesafe: 'TypeSafe',
}

const tool = (
  sdk: Sdk,
  slug: string,
  name: string,
  call: string,
  endpoint: string | null,
  about: string,
): Tool => ({ sdk, slug, name, call, endpoint, about })

const TEXT = [
  tool(
    'openai',
    'chat',
    'Chat',
    'chat.completions.create',
    'chat_completions',
    'Talk with a model. It sees the whole conversation each time.',
  ),
  tool(
    'openai',
    'responses',
    'Responses',
    'responses.create',
    'responses',
    "Talk with a model, through OpenAI's newer endpoint for conversations.",
  ),
  tool(
    'openai',
    'completions',
    'Completions',
    'completions.create',
    'completions',
    'Give the start of a text, and the model goes on with it. An older endpoint.',
  ),
  tool(
    'openai',
    'embeddings',
    'Embeddings',
    'embeddings.create',
    'embeddings',
    'Turn texts into numbers that say what they mean, to see how alike they are.',
  ),
  tool(
    'openai',
    'moderation',
    'Moderation',
    'moderations.create',
    'moderations',
    'Check a text for harmful content.',
  ),
  tool(
    'openai',
    'decisions',
    'Decisions',
    'decisions.create',
    'decisions',
    'Ask questions about a text, and get how likely each answer is.',
  ),
  tool(
    'openai',
    'compaction',
    'Compaction',
    'responses.compact',
    'responses_compact',
    'Make a long conversation shorter, so that going on with it costs less.',
  ),
  tool(
    'openai',
    'token-count',
    'Token count',
    'responses.inputTokens.count',
    'responses_input_tokens',
    'See how many tokens a text is before you send it. Counting is free.',
  ),
  tool(
    'openai',
    'models',
    'Models',
    'models.list',
    null,
    'The models that a program with the OpenAI SDK can use now.',
  ),
]

const IMAGES = [
  tool(
    'openai',
    'image-generation',
    'Image generation',
    'images.generate',
    'image_generations',
    'Describe a picture, and the model makes it.',
  ),
  tool(
    'openai',
    'image-edits',
    'Image edits',
    'images.edit',
    'image_edits',
    'Say what should change in a picture of yours, or give several to put together.',
  ),
  tool(
    'openai',
    'image-variations',
    'Image variations',
    'images.createVariation',
    'image_variations',
    'Get other pictures that look like one of yours.',
  ),
]

const AUDIO = [
  tool(
    'openai',
    'speech',
    'Speech',
    'audio.speech.create',
    'speech',
    'Hear a text read aloud, in the voice that you choose.',
  ),
  tool(
    'openai',
    'transcription',
    'Transcription',
    'audio.transcriptions.create',
    'transcriptions',
    'Get what a recording says as text, or as subtitles.',
  ),
  tool(
    'openai',
    'translation',
    'Translation',
    'audio.translations.create',
    'translations',
    'Get what a recording says in English, whatever language it is in.',
  ),
  tool(
    'openai',
    'realtime',
    'Realtime',
    'realtime.connect',
    'realtime',
    'Talk with a model out loud. You can interrupt it, as in a phone call.',
  ),
]

const ANTHROPIC = [
  tool(
    'anthropic',
    'messages',
    'Messages',
    'messages.create',
    'messages',
    'Talk with a model. It sees the whole conversation each time.',
  ),
  tool(
    'anthropic',
    'messages-token-count',
    'Token count',
    'messages.countTokens',
    'messages_count_tokens',
    'See how many tokens a message is before you send it. Counting is free.',
  ),
  tool(
    'anthropic',
    'anthropic-models',
    'Models',
    'models.list',
    null,
    'The models that a program with the Anthropic SDK can use now.',
  ),
]

const TYPESAFE = [
  tool(
    'typesafe',
    'system-one',
    'System One',
    'systemOne',
    'systemone',
    'Ask questions about a text, and get how likely each answer is.',
  ),
  tool(
    'typesafe',
    'typesafe-models',
    'Models',
    'models.list',
    null,
    'The models that a program with the TypeSafe SDK can use now.',
  ),
]

const GROUPS: Record<string, readonly Tool[]> = {
  [SDKS.openai]: TEXT,
  [`${SDKS.openai} images`]: IMAGES,
  [`${SDKS.openai} audio`]: AUDIO,
  [SDKS.anthropic]: ANTHROPIC,
  [SDKS.typesafe]: TYPESAFE,
}

export const TOOLS = Object.values(GROUPS).flat()

export function toolAt(slug: string | undefined): Tool | undefined {
  return TOOLS.find((one) => one.slug === slug)
}

export function offersOf(served: readonly ServedModel[], prices: readonly PriceForSale[]): Offer[] {
  return served.flatMap(({ model, endpoints }) => {
    const price = prices.find((one) => one.model === model)
    if (!price) return []
    const input = price.unit === 'token' ? (price.input_per_million ?? null) : null
    const minute = price.per_minute ?? null
    return [{ model, endpoints, price: priceOf(price), input, minute, currency: price.currency }]
  })
}

function priceOf(price: PriceForSale): string {
  return priceText({
    currency: price.currency,
    unit: price.unit,
    input: price.input_per_million ?? '0',
    cached: null,
    output: price.output_per_million ?? '0',
    minute: price.per_minute ?? null,
    characters: price.per_million_characters ?? null,
    image: price.per_image ?? null,
  })
}

export function offersFor(offers: readonly Offer[], { endpoint }: Tool): Offer[] {
  return offers.filter(({ endpoints }) => endpoint !== null && endpoints.includes(endpoint))
}

/** Every endpoint, by SDK. One that no model serves now is listed too, and says so. */
export function groupsOf(offers: readonly Offer[], current: Tool): ToolGroup[] {
  return Object.entries(GROUPS).map(([name, tools]) => ({
    name,
    tools: tools.map((one) => ({
      to: `/playground/${one.slug}`,
      name: one.name,
      current: one === current,
      ready: one.endpoint === null || offersFor(offers, one).length > 0,
    })),
  }))
}
