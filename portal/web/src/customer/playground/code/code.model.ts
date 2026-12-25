import type { Sdk, Tool } from '../playground.types.ts'
import { filesIn } from '../run/run.model.ts'
import type { Sample } from './code.types.ts'

type Style = {
  step: string
  words: Record<'true' | 'false' | 'null', string>
  /** One named part of an object. */
  pair: (name: string, value: string) => string
  /** One of the person's own files, by its name in quotes. */
  file: (name: string) => string
}

const PYTHON: Style = {
  step: '    ',
  words: { true: 'True', false: 'False', null: 'None' },
  pair: (name, value) => `${JSON.stringify(name)}: ${value}`,
  file: (name) => `open(${name}, "rb")`,
}
const JAVASCRIPT: Style = {
  step: '  ',
  words: { true: 'true', false: 'false', null: 'null' },
  pair: (name, value) => `${/^[a-z_]\w*$/i.test(name) ? name : JSON.stringify(name)}: ${value}`,
  file: (name) => `createReadStream(${name})`,
}

const WIDTH = 72

/**
 * Parts between two brackets: on one line if they fit there, and otherwise on a line each.
 * `before` is what stands on the first line already.
 */
function between(
  brackets: string,
  parts: string[],
  { step }: Style,
  depth = 0,
  before = '',
): string {
  const [open, close] = brackets
  const line = `${open}${parts.join(', ')}${close}`
  const margin = step.repeat(depth)
  if (margin.length + before.length + line.length <= WIDTH && !line.includes('\n')) return line
  return `${open}\n${parts.map((part) => `${margin}${step}${part},\n`).join('')}${margin}${close}`
}

/** A value as somebody would write it in a program. */
function literal(value: unknown, style: Style, depth = 0, before = ''): string {
  if (typeof value === 'string' || typeof value === 'number') return JSON.stringify(value)
  if (value instanceof File) return style.file(JSON.stringify(value.name))
  if (typeof value !== 'object' || value === null) return style.words[`${value as boolean | null}`]
  const deeper = (part: unknown) => literal(part, style, depth + 1)
  if (Array.isArray(value)) return between('[]', value.map(deeper), style, depth, before)
  const pairs = Object.entries(value).map(([name, part]) => style.pair(name, deeper(part)))
  return between('{}', pairs, style, depth, before)
}

/** How a program sets up each SDK. A retry can be a second paid request, so there are none. */
const SETUP: Record<Sdk, (url: string) => Record<'python' | 'javascript', string>> = {
  openai: (url) => ({
    python: `from openai import OpenAI

client = OpenAI(base_url="${url}/v1", api_key="your key", max_retries=0)`,
    javascript: `import OpenAI from 'openai'

const client = new OpenAI({ baseURL: '${url}/v1', apiKey: 'your key', maxRetries: 0 })`,
  }),
  anthropic: (url) => ({
    python: `from anthropic import Anthropic

client = Anthropic(base_url="${url}", api_key="your key", max_retries=0)`,
    javascript: `import Anthropic from '@anthropic-ai/sdk'

const client = new Anthropic({ baseURL: '${url}', apiKey: 'your key', maxRetries: 0 })`,
  }),
  typesafe: (url) => ({
    python: `from typesafe_sdk import RetryPolicy, TypeSafeClient

client = TypeSafeClient(
    base_url="${url}",
    api_key="your key",
    retry=RetryPolicy(max_retries=0),
    compression=False,
)`,
    javascript: `import { TypeSafeClient } from '@typesafe-ai/sdk'

const client = new TypeSafeClient({
  baseURL: '${url}',
  apiKey: 'your key',
  retry: { maxRetries: 0 },
  compression: false,
})`,
  }),
}

/** What to do with the answer, in Python and in JavaScript. */
type Reading = readonly [python: string, javascript: string]

const printed = (python: string, javascript = python): Reading => [
  `print(${python})`,
  `console.log(${javascript})`,
]

/** Prints a streamed answer as it arrives. `python` and `javascript` give the new part's text. */
const arriving = (python: string, javascript: string, only?: Reading): Reading => {
  const print = `print(${python}, end="")`
  const write = `process.stdout.write(${javascript})`
  return [
    `for part in answer:\n    ${only ? `if ${only[0]}:\n        ` : ''}${print}`,
    `for await (const part of answer) {\n  ${only ? `if (${only[1]}) ` : ''}${write}\n}`,
  ]
}

/** Keeps each picture as a file. */
const PICTURES: Reading = [
  `for number, picture in enumerate(answer.data, 1):
    with open(f"picture-{number}.png", "wb") as file:
        file.write(base64.b64decode(picture.b64_json))`,
  `for (const [place, picture] of answer.data.entries()) {
  writeFileSync(\`picture-\${place + 1}.png\`, Buffer.from(picture.b64_json, 'base64'))
}`,
]

const WHOLE: Record<string, Reading> = {
  chat: printed('answer.choices[0].message.content'),
  responses: printed('answer.output_text'),
  messages: [
    'for block in answer.content:\n    if block.type == "text":\n        print(block.text)',
    "for (const block of answer.content) {\n  if (block.type === 'text') console.log(block.text)\n}",
  ],
  completions: printed('answer.choices[0].text'),
  embeddings: printed('len(answer.data[0].embedding)', 'answer.data[0].embedding.length'),
  moderation: printed('answer.results[0].flagged'),
  decisions: printed('answer.answers'),
  'system-one': printed('answer.answers'),
  compaction: printed('answer.usage'),
  'token-count': printed('answer.input_tokens'),
  'messages-token-count': printed('answer.input_tokens'),
  'image-generation': PICTURES,
  'image-edits': PICTURES,
  'image-variations': PICTURES,
}

/** How to read an answer whose form depends on the format that was asked for. */
function readIn(slug: string, format: string): Reading | undefined {
  if (slug === 'speech') {
    const file = `speech.${format}`
    return [
      `answer.write_to_file("${file}")`,
      `writeFileSync('${file}', Buffer.from(await answer.arrayBuffer()))`,
    ]
  }
  if (slug !== 'transcription' && slug !== 'translation') return
  return printed(format === 'srt' || format === 'vtt' ? 'answer' : 'answer.text')
}

/** What a program needs besides the SDK, to read files and to keep them. */
function needsOf(request: object, [python, javascript]: Reading): Reading {
  const names = [
    ...(filesIn(request).length > 0 ? ['createReadStream'] : []),
    ...(javascript.includes('writeFileSync') ? ['writeFileSync'] : []),
  ]
  return [
    python.includes('base64') ? 'import base64\n\n' : '',
    names.length > 0 ? `import { ${names.join(', ')} } from 'node:fs'\n` : '',
  ]
}

const STREAMED: Record<string, Reading> = {
  chat: arriving('part.choices[0].delta.content or ""', "part.choices[0].delta.content ?? ''"),
  responses: arriving('part.delta', 'part.delta', [
    'part.type == "response.output_text.delta"',
    "part.type === 'response.output_text.delta'",
  ]),
  messages: arriving('part.delta.text', 'part.delta.text', [
    'part.type == "content_block_delta" and part.delta.type == "text_delta"',
    "part.type === 'content_block_delta' && part.delta.type === 'text_delta'",
  ]),
  completions: arriving('part.choices[0].text', 'part.choices[0].text'),
}

const LISTED: Record<Sdk, Reading> = {
  openai: [
    'for model in client.models.list():\n    print(model.id)',
    'for await (const model of client.models.list()) {\n  console.log(model.id)\n}',
  ],
  anthropic: [
    'for model in client.models.list():\n    print(model.id)',
    'for await (const model of client.models.list()) {\n  console.log(model.id)\n}',
  ],
  typesafe: [
    'for model in client.models.list().models:\n    print(model.name)',
    'for (const model of await client.models.list()) {\n  console.log(model.name)\n}',
  ],
}

/** Python writes `count_tokens` for what JavaScript calls `countTokens`. */
const snake = (name: string) => name.replace(/[A-Z]/g, (letter) => `_${letter.toLowerCase()}`)

function askedIn(tool: Tool, request: object): Reading {
  if (tool.endpoint === null) {
    if (!('model' in request)) return LISTED[tool.sdk]
    const name = JSON.stringify(request.model)
    return printed(`client.models.retrieve(${name})`, `await client.models.retrieve(${name})`)
  }
  const named = Object.entries(request).map(
    ([name, value]) => `${name}=${literal(value, PYTHON, 1)}`,
  )
  const format = 'response_format' in request ? String(request.response_format) : ''
  const read =
    readIn(tool.slug, format) ??
    ('stream' in request ? STREAMED : WHOLE)[tool.slug] ??
    printed('answer')
  const python = `answer = client.${snake(tool.call)}`
  const javascript = `const answer = await client.${tool.call}(`
  return [
    `${python}${between('()', named, PYTHON, 0, python)}\n${read[0]}`,
    `${javascript}${literal(request, JAVASCRIPT, 0, javascript)})\n${read[1]}`,
  ]
}

/** The same request as a program that works once a key is put in. */
export function samplesOf(tool: Tool, request: object, url: string): Sample[] {
  const setup = SETUP[tool.sdk](url)
  const asked = askedIn(tool, request)
  const needs = needsOf(request, asked)
  return [
    { name: 'This request in Python', code: `${needs[0]}${setup.python}\n${asked[0]}` },
    { name: 'This request in JavaScript', code: `${needs[1]}${setup.javascript}\n${asked[1]}` },
  ]
}
