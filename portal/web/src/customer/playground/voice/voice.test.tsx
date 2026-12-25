import { afterEach, beforeEach, describe, expect, test, vi } from 'vitest'
import { userEvent } from 'vitest/browser'
import { page as listed, open, record } from '../../../test/playground.tsx'
import { sockets } from '../../../test/sockets.ts'
import { QUIET_MINUTES } from './call.ts'
import { clock, costOf, endingOf, packed, packer, unpacked } from './voice.model.ts'

const silence = (seconds: number) => packed(Array.from({ length: 24_000 * seconds }, () => 0))
const started = [
  { type: 'playground.started', request_id: 'req-1' },
  { type: 'session.created', session: {} },
]
const words = (item_id: string, delta: string) => ({
  type: 'response.output_audio_transcript.delta',
  item_id,
  delta,
})
const sound = (item_id: string, seconds: number) => ({
  type: 'response.output_audio.delta',
  item_id,
  delta: silence(seconds),
})
const begun = { type: 'response.created', response: {} }
const done = { type: 'response.done', response: {} }
const refused = (message: string, more: object = {}) =>
  ({ type: 'error', error: { type: 'invalid_request_error', message, ...more } }) as never

let lines: ReturnType<typeof sockets>
beforeEach(() => {
  lines = sockets()
})
afterEach(() => {
  history.replaceState(null, '', '/')
  vi.unstubAllGlobals()
  vi.useRealTimers()
})

/** The page during a call. Without a microphone, unless there is one to use. */
async function calling(given: Parameters<typeof open>[1] = {}, microphone = false) {
  const { page, asked } = await open('realtime', given)
  const box = page.getByLabelText('Use the microphone')
  await expect.element(box).toBeChecked()
  if (!microphone) await box.click()
  await page.getByRole('button', { name: 'Start the call' }).click()
  await expect.poll(lines.count).toBe(1)
  const line = lines.last()
  const talk = page.getByRole('region', { name: 'Conversation' })
  const said = () =>
    talk
      .getByRole('listitem')
      .elements()
      .map((one) => one.textContent)
  const say = async (text: string) => {
    await page.getByLabelText('Or type what you want to say').fill(text)
    await userEvent.keyboard('{Enter}')
  }
  return { page, asked, line, said, say, status: page.getByRole('status') }
}

/** A microphone that hears a tone. */
function microphone() {
  const heard: MediaStreamTrack[] = []
  const asked = vi.spyOn(navigator.mediaDevices, 'getUserMedia').mockImplementation(async () => {
    const context = new AudioContext()
    const tone = new OscillatorNode(context)
    const out = new MediaStreamAudioDestinationNode(context)
    tone.connect(out)
    tone.start()
    heard.push(...out.stream.getTracks())
    return out.stream
  })
  return { asked, heard }
}

const loudest = (sound: unknown) => Math.max(...unpacked(String(sound)).map(Math.abs))

test('a call is held in writing, heard, charged and shown as code', async () => {
  const play = vi.spyOn(AudioBufferSourceNode.prototype, 'start')
  const { page, line, said, say, status } = await calling({
    'GET /api/requests': listed(record({ seconds: 2, retail_amount: '0.02' })),
  })
  expect(line.url.href).toBe(
    `${location.origin.replace('http', 'ws')}/api/playground/v1/realtime?model=caller`,
  )
  expect(line.protocols[0]).toBe('realtime')
  await expect.element(status).toHaveTextContent('Calling')
  await expect.element(page.getByText(/so far$/)).not.toBeInTheDocument()
  await expect.element(page.getByLabelText(/^Or type/)).not.toBeInTheDocument()
  line.tell(...started)
  await expect.element(status).toHaveTextContent('Listening')
  await expect.element(page.getByRole('button', { name: /^Microphone/ })).not.toBeInTheDocument()
  expect(line.sent).toEqual([
    {
      type: 'session.update',
      session: { type: 'realtime', instructions: 'Keep your answers short and friendly.' },
    },
  ])

  await say('Good morning')
  expect(line.sent.slice(1)).toEqual([
    {
      type: 'conversation.item.create',
      item: {
        type: 'message',
        role: 'user',
        content: [{ type: 'input_text', text: 'Good morning' }],
      },
    },
    { type: 'response.create' },
  ])
  line.tell(begun, words('a', 'Good '), sound('a', 0.1), words('a', 'day'), sound('a', 0.2))
  await expect.element(status).toHaveTextContent('Answering')
  await expect.poll(said).toEqual(['YouGood morning', 'ModelGood day'])
  // One piece starts where the last one ends.
  const [first = 0, second = 0] = play.mock.calls.map(([when]) => when)
  expect(second - first).toBeCloseTo(0.1)
  line.tell(done)
  await expect.element(status).toHaveTextContent('Listening')
  await expect.element(page.getByText('About $0.01 so far')).toBeVisible()

  await page.getByRole('button', { name: 'Hang up' }).click()
  expect(line.readyState).toBe(3)
  await expect.element(page.getByText(/tokens out, 2 seconds of audio$/)).toBeVisible()
  await expect.element(page.getByText('$0.02')).toBeVisible()
  await expect.element(page.getByText(/stopped it/)).not.toBeInTheDocument()
  expect(said()).toHaveLength(2)
  await page.getByText('A call like this in Python').click()
  await expect.element(page.getByText(/client\.realtime\.connect\(model="caller"\)/)).toBeVisible()
})

test('what a person says takes its place before its words are known', async () => {
  const { line, said, status } = await calling()
  line.tell(...started, { type: 'input_audio_buffer.speech_started', item_id: 'me' } as never)
  await expect.element(status).toHaveTextContent('Hearing you')
  await expect.poll(said).toEqual(['You…'])
  line.tell({ type: 'input_audio_buffer.speech_stopped' }, begun, words('a', 'Hello'), {
    type: 'conversation.item.input_audio_transcription.completed',
    item_id: 'me',
    transcript: 'Good morning',
  } as never)
  await expect.poll(said).toEqual(['YouGood morning', 'ModelHello'])
})

test.each(['speaking', 'typing'])('somebody interrupts an answer by %s', async (how) => {
  const stop = vi.spyOn(AudioBufferSourceNode.prototype, 'stop')
  const { page, line, say } = await calling()
  line.tell(...started, begun, words('a', 'A long story'), sound('a', 5), sound('a', 5))
  await new Promise((resolve) => setTimeout(resolve, 400))
  const cancels = how === 'typing'
  if (cancels) await say('Stop')
  else line.tell({ type: 'input_audio_buffer.speech_started', item_id: 'me' } as never)
  expect(stop).toHaveBeenCalledTimes(2)
  const [cut] = line.of('conversation.item.truncate')
  expect(cut).toMatchObject({ item_id: 'a', content_index: 0 })
  expect(cut?.audio_end_ms).toBeGreaterThan(50)
  expect(cut?.audio_end_ms).toBeLessThan(5000)
  // A model that hears speech stops by itself.
  expect(line.of('response.cancel')).toHaveLength(cancels ? 1 : 0)
  line.tell(refused('Something else'))
  // An answer had ended already, which the page needn't tell.
  line.tell(refused('Nothing to cancel', { event_id: 'aside' }))
  await expect.element(page.getByText('Something else')).toBeVisible()
  await expect.element(page.getByText('Nothing to cancel')).not.toBeInTheDocument()
  line.tell(begun)
  await expect.element(page.getByText('Something else')).not.toBeInTheDocument()
})

test('the microphone is heard, muted, and let go at the end', async () => {
  const { heard } = microphone()
  const { page, line, status } = await calling({}, true)
  const sent = () => line.of('input_audio_buffer.append')
  await new Promise((resolve) => setTimeout(resolve, 200))
  expect(line.sent).toEqual([]) // Nobody listens yet.
  line.tell(...started)
  await expect.poll(() => sent().length).toBeGreaterThan(1)
  expect(unpacked(String(sent()[0]?.audio))).toHaveLength(2400)
  await expect.poll(() => loudest(sent().at(-1)?.audio)).toBeGreaterThan(0.5)
  await page.getByRole('button', { name: 'Microphone off' }).click()
  await expect.element(status).toHaveTextContent('Your microphone is off')
  await expect.poll(() => loudest(sent().at(-1)?.audio)).toBe(0)
  await page.getByRole('button', { name: 'Microphone on' }).click()
  await expect.poll(() => loudest(sent().at(-1)?.audio)).toBeGreaterThan(0.5)
  await page.getByRole('button', { name: 'Hang up' }).click()
  await expect.element(page.getByRole('button', { name: 'Start the call' })).toBeVisible()
  expect(heard.map(({ readyState }) => readyState)).toEqual(['ended'])
})

test('without leave to use the microphone, no call is made', async () => {
  vi.spyOn(navigator.mediaDevices, 'getUserMedia').mockRejectedValue(new Error('denied'))
  const { page } = await open('realtime')
  await page.getByRole('button', { name: 'Start the call' }).click()
  await expect
    .element(page.getByRole('alert'))
    .toHaveTextContent(
      "The microphone can't be used. Allow it in your browser, or start the call without it",
    )
  expect(lines.count()).toBe(0)
})

test('where sound never starts, no call is made and nobody is asked for the microphone', async () => {
  // As in Firefox on a computer without a sound device.
  vi.spyOn(AudioContext.prototype, 'resume').mockReturnValue(new Promise(() => {}))
  vi.spyOn(AudioContext.prototype, 'state', 'get').mockReturnValue('suspended')
  const { asked } = microphone()
  const { page } = await open('realtime')
  const box = page.getByLabelText('Use the microphone')
  await page.getByRole('button', { name: 'Start the call' }).click()
  await expect
    .poll(() => page.getByRole('alert').element().textContent, { timeout: 5000 })
    .toMatch(/^Your browser found nothing to play sound with/)
  expect(asked).not.toHaveBeenCalled()
  expect(lines.count()).toBe(0)
  // A call in writing works all the same.
  await box.click()
  await page.getByRole('button', { name: 'Start the call' }).click()
  await expect.poll(lines.count).toBe(1)
})

test('a microphone whose sound cannot be read is let go', async () => {
  const { heard } = microphone()
  vi.spyOn(AudioWorklet.prototype, 'addModule').mockRejectedValue(new Error('No such module'))
  const { page } = await open('realtime')
  await page.getByRole('button', { name: 'Start the call' }).click()
  await expect.element(page.getByRole('alert')).toHaveTextContent('No such module')
  expect(heard.map(({ readyState }) => readyState)).toEqual(['ended'])
})

test("a model that can't answer says so in plain words, and the call goes on", async () => {
  const { page, line, status } = await calling()
  line.tell(...started, begun)
  // As a real runner sent it, once its own language model had gone.
  const own = { type: 'server_error', code: 'generation_failed' }
  line.tell(refused('[Errno 104] Connection reset by peer', own))
  line.tell({ type: 'response.done', response: { status: 'failed' } } as never)
  await expect.element(page.getByText(/The model had a problem and couldn't answer/)).toBeVisible()
  await expect.element(page.getByText(/Errno/)).not.toBeInTheDocument()
  await expect.element(status).toHaveTextContent('Listening')
  line.tell(begun)
  await expect.element(page.getByText(/The model had a problem/)).not.toBeInTheDocument()
})

test('a call that is refused says why, once', async () => {
  const { page, line } = await calling()
  const message = 'Every runner is busy. Try again in a minute'
  line.tell(refused(message))
  line.close(1008)
  await expect.element(page.getByRole('alert')).toHaveTextContent(message)
  expect(page.getByText(message).elements()).toHaveLength(1)
  await expect.element(page.getByText(/^Took/)).not.toBeInTheDocument()
})

test('a call that is never answered says so', async () => {
  const { page, line } = await calling()
  line.close(1006)
  await expect
    .element(page.getByRole('alert'))
    .toHaveTextContent("The call couldn't start. Check your connection")
})

test('somebody hangs up before the call is answered', async () => {
  const { page, line } = await calling()
  await page.getByRole('button', { name: 'Hang up' }).click()
  await expect.element(page.getByRole('button', { name: 'Start the call' })).toBeVisible()
  expect(line.readyState).toBe(3)
  await expect.element(page.getByText(/broke off|couldn't start/)).not.toBeInTheDocument()
})

test('somebody hangs up while the browser asks about the microphone', async () => {
  const { asked, heard } = microphone()
  const allowed = Promise.withResolvers<void>()
  const allow = asked.getMockImplementation()
  asked.mockImplementation(async (wanted) => {
    await allowed.promise
    return (allow as NonNullable<typeof allow>)(wanted)
  })
  const { page } = await open('realtime')
  await page.getByRole('button', { name: 'Start the call' }).click()
  await page.getByRole('button', { name: 'Hang up' }).click()
  allowed.resolve()
  await expect.element(page.getByRole('button', { name: 'Start the call' })).toBeVisible()
  expect(lines.count()).toBe(0)
  expect(heard.map(({ readyState }) => readyState)).toEqual(['ended'])
})

test('a call that breaks off says why, and the next starts with the same settings', async () => {
  const { page, line } = await calling()
  line.tell(...started)
  line.close(1008, 'credit_balance_exhausted')
  await expect
    .element(page.getByText('The call ended, because your balance is used up.'))
    .toBeVisible()
  await expect.element(page.getByText(/^Took/)).toBeVisible()
  await expect.element(page.getByLabelText('Use the microphone')).not.toBeChecked()
  await page.getByLabelText('Instructions for the model').fill('')
  await page.getByLabelText(/^Voice/).fill('marin')
  await page.getByRole('button', { name: 'Start the call' }).click()
  await expect.poll(lines.count).toBe(2)
  lines.last().tell(...started)
  const audio = { output: { voice: 'marin' } }
  expect(lines.last().sent[0]?.session).toEqual({ type: 'realtime', audio })
})

test('a forgotten call ends by itself', async () => {
  const { page, line } = await calling()
  vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] })
  line.tell(...started)
  vi.advanceTimersByTime(QUIET_MINUTES * 60_000 - 1)
  line.tell(begun, done)
  vi.advanceTimersByTime(QUIET_MINUTES * 60_000 - 1)
  expect(line.readyState).toBe(1)
  vi.advanceTimersByTime(1)
  vi.useRealTimers()
  expect(line.readyState).toBe(3)
  await expect
    .element(page.getByText('The call ended, because nothing was said for 2 minutes.'))
    .toBeVisible()
})

test('leaving the page hangs up, and coming back to the window does not', async () => {
  const none = { body: { data: [] } }
  const first = { body: { data: [{ model: 'caller', endpoints: ['realtime'] }] } }
  const { page, line, asked } = await calling({ 'GET /api/playground/models': [first, none] })
  line.tell(...started)
  // By then the list is an old one.
  const later = Date.now() + 60_000
  vi.spyOn(Date, 'now').mockReturnValue(later)
  for (const event of ['visibilitychange', 'offline', 'online']) {
    window.dispatchEvent(new Event(event))
  }
  await new Promise((resolve) => setTimeout(resolve, 100))
  expect(asked.filter(({ call }) => call.includes('/playground/models'))).toHaveLength(1)
  expect(line.readyState).toBe(1)
  await page.getByRole('link', { name: 'Usage' }).click()
  await expect.poll(() => line.readyState).toBe(3)
})

describe('sound', () => {
  test.each([
    [48_000, 2],
    [24_000, 1],
    [16_000, 2 / 3],
    [44_100, 1.8375],
  ])('from %i samples a second becomes 24,000, however it is cut', (rate, step) => {
    const heard = Float32Array.from({ length: rate / 2 }, (_, at) => at / rate)
    const sent: Float32Array[] = []
    const take = packer(rate, (piece) => sent.push(unpacked(piece)))
    for (let at = 0; at < heard.length; at += 128) take(heard.slice(at, at + 128))
    // Half a second is five pieces, but for a last sample that may still be missing.
    expect(sent.length).toBeGreaterThanOrEqual(4)
    expect(sent.every(({ length }) => length === 2400)).toBe(true)
    // Each sample is the middle of the stretch that it stands for.
    for (const [place, one] of [sent[0]?.[7], sent[3]?.[2399]].entries()) {
      const at = place === 0 ? 7 : 4 * 2400 - 1
      expect(one).toBeCloseTo((at * step + step / 2 - 0.5) / rate, 3)
    }
  })

  test('that is too loud is cut, and not turned over', () => {
    expect([...unpacked(packed([2, -2, 0]))]).toEqual([32_767 / 32_768, -32_767 / 32_768, 0])
  })

  test('that is not whole samples loses only its end', () => {
    expect(unpacked(btoa('\0\0\0'))).toHaveLength(1)
  })
})

test('times, costs and endings are said plainly', () => {
  expect([0, 9, 65, 3600].map(clock)).toEqual(['0:00', '0:09', '1:05', '60:00'])
  expect([0, 59, 89].map((seconds) => costOf(seconds, '0.6', 'usd'))).toEqual([
    '$0.01',
    '$0.60',
    '$0.90',
  ])
  expect([costOf(9, '0', 'usd'), costOf(9, null, 'usd')]).toEqual([null, null])
  expect(endingOf(1000, '')).toBe('The model hung up.')
  expect(endingOf(1011, 'session_lost')).toMatch(/^The call was lost/)
  expect(endingOf(1006, '')).toMatch(/^The call broke off/)
})
