// The page loads these when they are first needed, which can take longer than a test waits.
import '@anthropic-ai/sdk'
import '@typesafe-ai/sdk'
import 'openai'
import 'openai/realtime/websocket'
import '../customer/playground/PlaygroundPage.tsx'
import { render } from 'vitest-browser-react'
import type { CustomerRequest, PriceForSale } from '../api/generated/customer.ts'
import { CustomerApp } from '../customer/CustomerApp.tsx'
import { ann, answers } from './answers.ts'

const token = { currency: 'usd', input_per_million: '1', output_per_million: '2' }
const PRICES: PriceForSale[] = [
  { model: 'talker', unit: 'token', ...token },
  { model: 'thinker', unit: 'token', ...token, input_per_million: '3' },
  { model: 'checker', unit: 'character', currency: 'usd', per_million_characters: '1' },
  { model: 'painter', unit: 'image', currency: 'usd', per_image: '0.03' },
  { model: 'speaker', unit: 'character', currency: 'usd', per_million_characters: '1' },
  { model: 'listener', unit: 'minute', currency: 'usd', per_minute: '0.6' },
  { model: 'caller', unit: 'minute', currency: 'usd', per_minute: '0.6' },
]
const TALKS = [
  'chat_completions',
  'responses',
  'messages',
  'completions',
  'embeddings',
  'decisions',
  'systemone',
  'responses_compact',
  'responses_input_tokens',
  'messages_count_tokens',
]
const SERVED = [
  { model: 'talker', endpoints: TALKS },
  { model: 'thinker', endpoints: ['chat_completions'] },
  { model: 'checker', endpoints: ['moderations', 'responses_input_tokens'] },
  { model: 'painter', endpoints: ['image_generations', 'image_edits', 'image_variations'] },
  { model: 'speaker', endpoints: ['speech'] },
  { model: 'listener', endpoints: ['transcriptions', 'translations'] },
  { model: 'caller', endpoints: ['realtime'] },
  { model: 'unpriced', endpoints: TALKS },
]

export const record = (more: Partial<CustomerRequest> = {}): CustomerRequest => ({
  id: 'req-1',
  created: 1_798_000_000,
  key_id: 'key-1',
  protocol: 'openai',
  model: 'talker',
  outcome: 'succeeded',
  billing_status: 'charged',
  input_tokens: 1200,
  cached_input_tokens: null,
  output_tokens: 34,
  seconds: null,
  characters: null,
  images: null,
  currency: 'usd',
  retail_amount: '0.001268',
  ...more,
})

export const page = (...data: CustomerRequest[]) => ({ body: { data, has_more: false } })

export const balance = (available: string) => ({
  body: { billing: 'prepaid', currency: 'usd', balance: '5', held: '0', available },
})

/** The playground at one endpoint, for somebody who is signed in. */
export async function open(slug: string, given: Parameters<typeof answers>[0] = {}) {
  history.replaceState(null, '', `/playground/${slug}`)
  const asked = answers({
    'GET /api/session': ann,
    'GET /api/balance': balance('4.5'),
    'GET /api/credits': { body: { data: [] } },
    'GET /api/connection': { body: { api_url: 'https://api.example.com' } },
    'GET /api/prices': { body: { data: PRICES } },
    'GET /api/playground/models': { body: { data: SERVED } },
    'GET /api/requests': page(record()),
    ...given,
  })
  const sent = () => asked.filter(({ call }) => call.includes('/api/playground/v1/'))
  return { page: await render(<CustomerApp />), asked, sent }
}
