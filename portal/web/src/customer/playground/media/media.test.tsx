import { afterEach, expect, test } from 'vitest'
import { file, refusal } from '../../../test/answers.ts'
import { page as listed, open, record } from '../../../test/playground.tsx'

afterEach(() => history.replaceState(null, '', '/'))

type Page = Awaited<ReturnType<typeof open>>['page']
const PNG =
  'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=='
const none = { input_tokens: null, output_tokens: null }
const picked = (name: string, size = 3) => new File([new Uint8Array(size)], name)
const made = (...pictures: string[]) => ({
  id: 'req-1',
  body: { created: 1, data: pictures.map((b64_json) => ({ b64_json })) },
})

function links(page: Page) {
  const found = page.getByRole('link', { name: /^Download/ }).elements() as HTMLAnchorElement[]
  return found.map((link) => [link.textContent, link.download, link.href])
}

test('pictures are made from words, and can be kept', async () => {
  const { page, sent } = await open('image-generation', {
    'POST /api/playground/v1/images/generations': made(PNG, '/9j/4AAQ', 'UklGRhIA'),
    'GET /api/requests': listed(record({ ...none, images: 3, retail_amount: '0.09' })),
  })
  await expect.element(page.getByText('$0.03 an image. You have $4.50 to spend.')).toBeVisible()
  await page.getByLabelText('What it should show').fill('A quay')
  await page.getByLabelText('Size').selectOptions('Wide, 1536 × 1024')
  await page.getByLabelText('How many').fill('3')
  await page.getByRole('button', { name: 'Make it' }).click()
  const first = page.getByRole('img', { name: 'Picture 1 of 3, made from: A quay' })
  await expect.element(first).toBeVisible()
  await expect.poll(() => (first.element() as HTMLImageElement).naturalWidth).toBe(1)
  expect(links(page)).toEqual([
    ['Download picture-1.png', 'picture-1.png', `data:image/png;base64,${PNG}`],
    ['Download picture-2.jpeg', 'picture-2.jpeg', 'data:image/jpeg;base64,/9j/4AAQ'],
    ['Download picture-3.webp', 'picture-3.webp', 'data:image/webp;base64,UklGRhIA'],
  ])
  await expect.element(page.getByText('3 images')).toBeVisible()
  await expect.element(page.getByText('$0.09')).toBeVisible()
  expect(sent()[0]?.body).toEqual({
    model: 'painter',
    prompt: 'A quay',
    size: '1536x1024',
    n: 3,
    response_format: 'b64_json',
  })
})

test('an answer without a picture is said to be that', async () => {
  const { page } = await open('image-generation', {
    'POST /api/playground/v1/images/generations': [
      { body: { created: 1 } },
      { body: { created: 1, data: [{ url: 'https://elsewhere.example/a.png' }] } },
    ],
  })
  for (const _ of [1, 2]) {
    await page.getByRole('button', { name: 'Make it' }).click()
    await expect.element(page.getByText('The model sent no picture.')).toBeVisible()
  }
  await expect.element(page.getByRole('img', { name: /picture/ })).not.toBeInTheDocument()
})

test('one picture is changed, or several with a mask', async () => {
  const { page, sent, asked } = await open('image-edits', {
    'POST /api/playground/v1/images/edits': made(PNG),
  })
  const pictures = page.getByLabelText('Your picture, or several')
  await pictures.upload(picked('quay.png'))
  await page.getByLabelText('What should change').fill('Make it night')
  await page.getByRole('button', { name: 'Change it' }).click()
  await expect
    .element(page.getByRole('img', { name: 'The picture, made from: Make it night' }))
    .toBeVisible()
  expect(sent()[0]?.body).toEqual([
    ['model', 'painter'],
    ['image', 'quay.png'],
    ['prompt', 'Make it night'],
    ['n', '1'],
    ['response_format', 'b64_json'],
  ])
  // The page's policy allows no other address, and OpenAI's SDK would try one before an upload.
  expect(asked.filter(({ call }) => !call.includes(' /api/'))).toEqual([])
  await pictures.upload([picked('quay.png'), picked('ship.png')])
  await page.getByLabelText(/^Mask/).upload(picked('mask.png'))
  await page.getByRole('button', { name: 'Change it' }).click()
  await expect.poll(sent).toHaveLength(2)
  expect(sent()[1]?.body).toEqual(
    expect.arrayContaining([
      ['image[]', 'quay.png'],
      ['image[]', 'ship.png'],
      ['mask', 'mask.png'],
    ]),
  )
})

test('others are made like a picture', async () => {
  const { page, sent } = await open('image-variations', {
    'POST /api/playground/v1/images/variations': made(PNG),
  })
  await expect.element(page.getByRole('textbox')).not.toBeInTheDocument()
  await page.getByRole('button', { name: 'Make others like it' }).click()
  expect(sent()).toHaveLength(0) // It needs a picture first.
  await page.getByLabelText('Your picture').upload(picked('quay.png'))
  await page.getByRole('button', { name: 'Make others like it' }).click()
  await expect.element(page.getByRole('img', { name: 'The picture' })).toBeVisible()
  expect(sent()[0]?.body).toContainEqual(['image', 'quay.png'])
})

test.each([
  ['image-edits', 'Your picture, or several', 'Change it'],
  ['image-variations', 'Your picture', 'Make others like it'],
  ['transcription', 'Recording', 'Write it down'],
  ['translation', 'Recording', 'Write it down'],
])('%s refuses a file that is too large before it is sent', async (slug, label, submit) => {
  const { page, sent } = await open(slug)
  await page.getByLabelText(label).upload(picked('large', 8_000_001))
  await page.getByRole('button', { name: submit }).click()
  await expect
    .element(page.getByRole('alert'))
    .toHaveTextContent('That is 8.1 MB. The most is 8 MB, for all files together')
  expect(sent()).toHaveLength(0)
})

test('files that are too large only together are refused too', async () => {
  const { page, sent } = await open('image-edits')
  const half = 5_000_000
  await page
    .getByLabelText('Your picture, or several')
    .upload([picked('quay.png', half), picked('ship.png', half)])
  await page.getByRole('button', { name: 'Change it' }).click()
  await expect
    .element(page.getByRole('alert'))
    .toHaveTextContent('That is 10 MB. The most is 8 MB, for all files together')
  expect(sent()).toHaveLength(0)
})

/** A tenth of a second of silence. */
function wav(): Uint8Array<ArrayBuffer> {
  const sound = new DataView(new ArrayBuffer(44 + 1600))
  const words = (at: number, text: string) =>
    [...text].forEach((letter, i) => {
      sound.setUint8(at + i, letter.charCodeAt(0))
    })
  words(0, 'RIFF')
  sound.setUint32(4, 36 + 1600, true)
  words(8, 'WAVEfmt ')
  sound.setUint32(16, 16, true)
  sound.setUint16(20, 1, true)
  sound.setUint16(22, 1, true)
  sound.setUint32(24, 8000, true)
  sound.setUint32(28, 16000, true)
  sound.setUint16(32, 2, true)
  sound.setUint16(34, 16, true)
  words(36, 'data')
  sound.setUint32(40, 1600, true)
  return new Uint8Array(sound.buffer)
}

test('a text is read aloud, and the sound can be kept', async () => {
  const { page, sent } = await open('speech', {
    'POST /api/playground/v1/audio/speech': [
      file('req-1', wav(), 'audio/wav'),
      file('req-1', wav(), 'audio/wav'),
    ],
    'GET /api/requests': listed(record({ ...none, characters: 5, retail_amount: '0.000005' })),
  })
  await page.getByLabelText('Text to read').fill('Hello')
  await page.getByRole('button', { name: 'Read it aloud' }).click()
  const player = page.getByLabelText('The text, read aloud')
  await expect.element(player).toBeVisible()
  await expect.poll(() => (player.element() as HTMLAudioElement).duration).toBeCloseTo(0.1)
  const [[, name, address] = []] = links(page)
  expect([name, address?.slice(0, 5)]).toEqual(['speech.wav', 'blob:'])
  await expect.element(page.getByText('5 characters')).toBeVisible()
  expect(sent()[0]?.body).toEqual({
    model: 'speaker',
    voice: 'alloy',
    input: 'Hello',
    response_format: 'wav',
  })

  await page.getByLabelText('Voice').fill('nova')
  await page.getByLabelText('Format').selectOptions('MP3')
  await page.getByLabelText(/^Speed/).fill('1.5')
  await page.getByRole('button', { name: 'Read it aloud' }).click()
  await expect.element(page.getByRole('link', { name: 'Download speech.mp3' })).toBeVisible()
  expect(sent()[1]?.body).toMatchObject({ voice: 'nova', response_format: 'mp3', speed: 1.5 })
  // The first sound isn't kept in memory once the second has taken its place.
  await expect(loaded(address ?? '')).rejects.toThrow()
})

/** Loads an address without `fetch`, which the tests stand in for. */
function loaded(address: string): Promise<void> {
  return new Promise((resolve, reject) => {
    const asked = new XMLHttpRequest()
    asked.open('GET', address)
    asked.onload = () => resolve()
    asked.onerror = () => reject(new Error('Nothing is there'))
    asked.send()
  })
}

test('a sound that breaks off is not played', async () => {
  const broken = new ReadableStream({
    start(controller) {
      controller.enqueue(new Uint8Array(9))
      controller.error(new TypeError('network error'))
    },
  })
  const { page } = await open('speech', {
    'POST /api/playground/v1/audio/speech': file('req-1', broken, 'audio/wav'),
  })
  await page.getByRole('button', { name: 'Read it aloud' }).click()
  await expect
    .element(page.getByRole('alert'))
    .toHaveTextContent('The answer broke off. Check your connection and try again')
  await expect.element(page.getByLabelText('The text, read aloud')).not.toBeInTheDocument()
})

const WHOLE = {
  text: 'Good day. Goodbye.',
  language: 'english',
  duration: 3725.25,
  segments: [
    { start: 0, end: 59.96, text: 'Good day.' },
    { start: 3661, end: 3725.25, text: 'Goodbye.' },
  ],
}

test('a recording is written down as text, with times, or as subtitles', async () => {
  const subtitles = '1\n00:00:00,000 --> 00:00:01,000\nGood day.\n'
  const { page, sent } = await open('transcription', {
    'POST /api/playground/v1/audio/transcriptions': [
      { id: 'req-1', body: { text: 'Good day.' } },
      { id: 'req-1', body: WHOLE },
      file('req-1', subtitles, 'application/x-subrip'),
      { id: 'req-1', body: { text: '' } },
    ],
    'GET /api/requests': listed(record({ ...none, seconds: 75, retail_amount: '0.75' })),
  })
  await page.getByLabelText('Recording').upload(picked('day.mp3'))
  const submit = page.getByRole('button', { name: 'Write it down' })
  await submit.click()
  await expect.element(page.getByText('Good day.')).toBeVisible()
  await expect.element(page.getByText('$0.75')).toBeVisible()
  expect(sent()[0]?.body).toEqual([
    ['model', 'listener'],
    ['file', 'day.mp3'],
    ['response_format', 'json'],
  ])

  await page.getByLabelText('Write it as').selectOptions('Text with times')
  await page.getByLabelText(/^Language/).fill('en')
  await page.getByLabelText(/^Names and unusual words/).fill('Relaywell')
  await submit.click()
  await expect.element(page.getByRole('table')).toBeVisible()
  const cells = page.getByRole('cell').elements()
  expect(cells.map((cell) => cell.textContent)).toEqual([
    ...['0:00.0', '1:00.0', 'Good day.'],
    ...['1:01:01.0', '1:02:05.3', 'Goodbye.'],
  ])
  const facts = page.getByRole('definition').elements()
  expect(facts.map((fact) => fact.textContent)).toEqual(['1:02:05.3', 'English'])
  expect(sent()[1]?.body).toEqual(
    expect.arrayContaining([
      ['response_format', 'verbose_json'],
      ['language', 'en'],
      ['prompt', 'Relaywell'],
    ]),
  )

  await page.getByLabelText('Write it as').selectOptions('Subtitles, SRT')
  await submit.click()
  await expect.element(page.getByText(/00:00:01,000/)).toBeVisible()
  const [[, name, address] = []] = links(page)
  expect(name).toBe('subtitles.srt')
  expect(decodeURIComponent(address ?? '')).toBe(`data:text/plain;charset=utf-8,${subtitles}`)

  await page.getByLabelText('Write it as').selectOptions('Text')
  await submit.click()
  await expect.element(page.getByText('Nothing is said.')).toBeVisible()
})

test('a recording is translated, without being asked for its language', async () => {
  const bare = { ...WHOLE, language: '', segments: undefined, duration: 1 }
  const { page, sent } = await open('translation', {
    'POST /api/playground/v1/audio/translations': [
      { body: bare },
      { body: { ...bare, text: '' } },
      refusal(400, 'The file is not a recording'),
    ],
  })
  await expect.element(page.getByLabelText(/^Language/)).not.toBeInTheDocument()
  await page.getByLabelText('Recording').upload(picked('jour.mp3'))
  await page.getByLabelText(/^Names and unusual words/).fill('Quai')
  await page.getByLabelText('Write it as').selectOptions('Text with times')
  const submit = page.getByRole('button', { name: 'Write it down' })
  await submit.click()
  await expect
    .element(page.getByRole('row', { name: '0:00.0 0:01.0 Good day. Goodbye.' }))
    .toBeVisible()
  const facts = page.getByRole('definition').elements()
  expect(facts.map((fact) => fact.textContent)).toEqual(['0:01.0'])
  expect(sent()[0]?.body).toContainEqual(['prompt', 'Quai'])
  await submit.click()
  await expect.element(page.getByText('Nothing is said.')).toBeVisible()
  await submit.click()
  await expect.element(page.getByRole('alert')).toHaveTextContent('The file is not a recording')
})
