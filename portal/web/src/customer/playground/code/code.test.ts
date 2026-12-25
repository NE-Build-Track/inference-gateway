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

test('files are read from the computer, and what is made is kept there', () => {
  const [quay, ship] = [new File([], 'quay.png'), new File([], 'my "ship".png')]
  const one = code('image-variations', { model: 'painter', image: quay })
  expect(one.python).toMatch(/^import base64\n\nfrom openai import OpenAI\n/)
  expect(one.python).toContain(
    'create_variation(\n    model="painter",\n    image=open("quay.png", "rb"),\n)',
  )
  expect(one.python).toContain('file.write(base64.b64decode(picture.b64_json))')
  expect(one.javascript).toMatch(
    /^import { createReadStream, writeFileSync } from 'node:fs'\nimport OpenAI from 'openai'\n/,
  )
  const several = code('image-edits', { model: 'painter', image: [quay, ship] })
  expect(several.javascript).toContain(
    'image: [createReadStream("quay.png"), createReadStream("my \\"ship\\".png")]',
  )
  const { python, javascript } = code('speech', { input: 'Hello', response_format: 'mp3' })
  expect(python).toMatch(/^from openai .*\nanswer\.write_to_file\("speech\.mp3"\)$/s)
  expect(javascript).toMatch(/^import { writeFileSync } from 'node:fs'\n/)
  expect(javascript).toContain("writeFileSync('speech.mp3', ")
})

test.each([
  ['json', 'answer.text'],
  ['verbose_json', 'answer.text'],
  ['srt', 'answer'],
  ['vtt', 'answer'],
])('a transcript as %s is printed from %s', (response_format, printed) => {
  for (const slug of ['transcription', 'translation']) {
    const { python, javascript } = code(slug, { response_format })
    expect(python?.split('\n').at(-1)).toBe(`print(${printed})`)
    expect(javascript?.split('\n').at(-1)).toBe(`console.log(${printed})`)
  }
})

test.each(TOOLS.filter((tool) => tool.endpoint !== null))('$slug reads its own answer', (tool) => {
  for (const sample of samplesOf(tool, { model: 'a' }, URL)) {
    expect(sample.code).not.toMatch(/(print|console\.log)\(answer\)/)
  }
})

test('a call is a program that opens a socket, with an address of its kind', () => {
  const session = { type: 'realtime', instructions: 'Be brief' }
  const { python, javascript } = code('realtime', { model: 'caller', session })
  expect(python).toContain(`client = OpenAI(base_url="${URL}/v1", api_key="your key", max_retries=0)
with client.realtime.connect(model="caller") as call:
    call.session.update(session={
        "type": "realtime",
        "instructions": "Be brief",
    })
    call.conversation.item.create(item={
        "type": "message",`)
  expect(javascript).toContain("baseURL: 'wss://api.example.com/v1'")
  expect(javascript).toContain(`const call = new OpenAIRealtimeWS({ model: "caller" }, client)
call.on('session.created', () => {
  call.send({
    type: "session.update",
    session: {type: "realtime", instructions: "Be brief"},
  })`)
})
