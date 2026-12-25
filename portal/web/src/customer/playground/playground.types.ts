export type Sdk = 'openai' | 'anthropic' | 'typesafe'

export type Tool = {
  /** Its place in the address, such as `/playground/chat`. */
  slug: string
  sdk: Sdk
  name: string
  about: string
  /** What the gateway calls it. Null for one that needs no model. */
  endpoint: string | null
  /** The SDK's own name for the call, in JavaScript. */
  call: string
}

/** A model that can be used now. */
export type Offer = {
  model: string
  endpoints: readonly string[]
  /** In words. */
  price: string
  /** For a million tokens sent, if it is sold by the token. */
  input: string | null
  /** For a minute, if it is sold by the time. */
  minute: string | null
  currency: string
}

export type ToolGroup = {
  name: string
  tools: readonly { to: string; name: string; current: boolean; ready: boolean }[]
}

/** `offer` is null for a tool that needs no model. */
export type PanelProps = { tool: Tool; offer: Offer | null }
