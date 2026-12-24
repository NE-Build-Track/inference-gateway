import type { SessionRequest } from '../voice/voice.types.ts'
import type { Sample } from './code.types.ts'
import { JAVASCRIPT, literal, PYTHON, type Style } from './literal.model.ts'

const SAID = {
  type: 'message',
  role: 'user',
  content: [{ type: 'input_text', text: 'Good morning' }],
}
const SOUND = 'Its sound comes in "response.output_audio.delta" events: base64, 16 bits, 24,000 Hz.'

/** A program that calls the model, says good morning and prints what it answers. */
export function callSamples({ model, session }: SessionRequest, url: string): Sample[] {
  const name = JSON.stringify(model)
  const part = (value: object, style: Style, before: string) => literal(value, style, 1, before)
  const python = `from openai import OpenAI

client = OpenAI(base_url="${url}/v1", api_key="your key", max_retries=0)
with client.realtime.connect(model=${name}) as call:
    call.session.update(session=${part(session, PYTHON, 'call.session.update(session=')})
    call.conversation.item.create(item=${part(SAID, PYTHON, 'call.conversation.item.create(item=')})
    call.response.create()
    # ${SOUND}
    for event in call:
        if event.type == "response.output_audio_transcript.delta":
            print(event.delta, end="")
        elif event.type == "error":
            raise SystemExit(event.error.message)
        elif event.type == "response.done":
            break`
  const update = { type: 'session.update', session }
  const create = { type: 'conversation.item.create', item: SAID }
  // The SDK takes http:// for https://, so the address says which kind of socket it is.
  const javascript = `// It needs two packages: openai and ws
import OpenAI from 'openai'
import { OpenAIRealtimeWS } from 'openai/realtime/ws'

const client = new OpenAI({ baseURL: '${url.replace(/^http/, 'ws')}/v1', apiKey: 'your key' })
const call = new OpenAIRealtimeWS({ model: ${name} }, client)
call.on('session.created', () => {
  call.send(${part(update, JAVASCRIPT, 'call.send(')})
  call.send(${part(create, JAVASCRIPT, 'call.send(')})
  call.send({ type: 'response.create' })
})
// ${SOUND}
call.on('response.output_audio_transcript.delta', ({ delta }) => process.stdout.write(delta))
call.on('response.done', () => call.close())
call.on('error', ({ message }) => {
  console.error(message)
  call.close()
})`
  return [
    { name: 'A call like this in Python', code: python },
    { name: 'A call like this in JavaScript', code: javascript },
  ]
}
