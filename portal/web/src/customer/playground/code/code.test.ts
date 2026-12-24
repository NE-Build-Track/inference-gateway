import { expect, test } from 'vitest'
import { TOOLS, toolAt } from '../playground.model.ts'
import type { Tool } from '../playground.types.ts'
import { samplesOf } from './code.model.ts'

const URL = 'https://api.example.com'
const code = (slug: string, request: object) => {
  const [python, javascript] = samplesOf(toolAt(slug) as Tool, request, URL)
  return { python: python?.code, javascript: javascript?.code }
}

test('a request is the same program in both languages', () => {
  const request = {
    model: 'talker',
    messages: [{ role: 'user', content: 'Say "hi"\nto me' }],
    max_completion_tokens: 50,
    stream: true,
  }
  expect(code('chat', request)).toEqual({
    python: `from openai import OpenAI

client = OpenAI(base_url="https://api.example.com/v1", api_key="your key", max_retries=0)
answer = client.chat.completions.create(
    model="talker",
    messages=[{"role": "user", "content": "Say \\"hi\\"\\nto me"}],
    max_completion_tokens=50,
    stream=True,
)
for part in answer:
    print(part.choices[0].delta.content or "", end="")`,
    javascript: `import OpenAI from 'openai'

const client = new OpenAI({ baseURL: 'https://api.example.com/v1', apiKey: 'your key', maxRetries: 0 })
const answer = await client.chat.completions.create({
  model: "talker",
  messages: [{role: "user", content: "Say \\"hi\\"\\nto me"}],
  max_completion_tokens: 50,
  stream: true,
})
for await (const part of answer) {
  process.stdout.write(part.choices[0].delta.content ?? '')
}`,
  })
})

test('names that JavaScript needs quoted are quoted, and nothing is None in Python', () => {
  const questions = { question_1: { criteria: { 'technical help': null, sales: null } } }
  const { python, javascript } = code('system-one', { state: 'x', questions })
  expect(python).toContain('client.system_one(')
  expect(python).toContain('{"technical help": None, "sales": None}')
  expect(javascript).toContain('client.systemOne(')
  expect(javascript).toContain('{"technical help": null, sales: null}')
})

test('a call that fits stays on one line', () => {
  const { python, javascript } = code('token-count', { model: 'a', input: 'b' })
  expect(python).toContain('\nanswer = client.responses.input_tokens.count(model="a", input="b")\n')
  expect(javascript).toContain(
    '\nconst answer = await client.responses.inputTokens.count({\n  model: "a",',
  )
})

test('models are listed, or one is looked up', () => {
  expect(code('models', {}).python).toContain('for model in client.models.list():')
  expect(code('typesafe-models', {}).python).toContain('client.models.list().models:')
  expect(code('anthropic-models', { model: 'org/a' })).toEqual({
    python: expect.stringContaining('print(client.models.retrieve("org/a"))'),
    javascript: expect.stringContaining('console.log(await client.models.retrieve("org/a"))'),
  })
})

test.each(TOOLS.filter((tool) => tool.endpoint !== null))('$slug reads its own answer', (tool) => {
  for (const sample of samplesOf(tool, { model: 'a' }, URL)) {
    expect(sample.code).not.toMatch(/(print|console\.log)\(answer\)/)
  }
})
