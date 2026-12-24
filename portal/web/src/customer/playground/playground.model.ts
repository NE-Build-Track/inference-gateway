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

export const TOOLS: readonly Tool[] = [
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

export function toolAt(slug: string | undefined): Tool | undefined {
  return TOOLS.find((one) => one.slug === slug)
}

export function offersOf(served: readonly ServedModel[], prices: readonly PriceForSale[]): Offer[] {
  return served.flatMap(({ model, endpoints }) => {
    const price = prices.find((one) => one.model === model)
    if (!price) return []
    const input = price.unit === 'token' ? (price.input_per_million ?? null) : null
    return [{ model, endpoints, price: priceOf(price), input, currency: price.currency }]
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
  return Object.entries(SDKS).map(([sdk, name]) => ({
    sdk: name,
    tools: TOOLS.filter((one) => one.sdk === sdk).map((one) => ({
      to: `/playground/${one.slug}`,
      name: one.name,
      current: one === current,
      ready: one.endpoint === null || offersFor(offers, one).length > 0,
    })),
  }))
}
