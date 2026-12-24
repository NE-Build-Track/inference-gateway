import type { OpenAI } from 'openai'
import { answerTo, explained, openai } from '../../../api/sdks.ts'
import type { Trying } from '../run/run.types.ts'
import { checkSize, picturesOf, transcriptOf } from './media.model.ts'
import type { PictureTool, RecordingTool, SpeechValues, Written } from './media.types.ts'
import { Pictures } from './Pictures.view.tsx'
import { Player } from './Player.tsx'
import { Transcript } from './Transcript.view.tsx'

const OWN = { value: '', label: "The model's own size" }
const SQUARE = { value: '1024x1024', label: 'Square, 1024 × 1024' }
const SHAPES = [
  OWN,
  SQUARE,
  { value: '1536x1024', label: 'Wide, 1536 × 1024' },
  { value: '1024x1536', label: 'Tall, 1024 × 1536' },
]
const SQUARES = [
  OWN,
  SQUARE,
  { value: '512x512', label: 'Square, 512 × 512' },
  { value: '256x256', label: 'Square, 256 × 256' },
]

/** What every request for pictures has. A link to one would lead away from the portal. */
const wanted = <Size extends string>({ size, many }: { size: string; many: string }) => ({
  ...(size && { size: size as Size }),
  n: Number(many),
  response_format: 'b64_json' as const,
})

type Generate = OpenAI.ImageGenerateParamsNonStreaming
export const GENERATION: PictureTool<Generate> = {
  form: {
    given: 'none',
    words: {
      label: 'What it should show',
      example: 'A lighthouse at dawn, in the style of a woodcut',
    },
    sizes: SHAPES,
    submit: 'Make it',
  },
  requestOf: (values, model) => ({
    model,
    prompt: values.prompt,
    ...wanted<'1024x1024'>(values),
  }),
  ask: async (request, { signal, began }) =>
    answerTo((await openai()).images.generate(request, { signal }), began),
  show: (found, { prompt }) => <Pictures {...picturesOf(found, prompt)} />,
}

type Edit = OpenAI.ImageEditParamsNonStreaming
export const EDITS: PictureTool<Edit> = {
  form: {
    given: 'several',
    words: { label: 'What should change', example: 'Make it night, with the lamp lit' },
    sizes: SHAPES,
    submit: 'Change it',
  },
  requestOf: ({ image, mask, ...values }, model) => ({
    model,
    image: image.length === 1 ? (image[0] as File) : image,
    ...(mask[0] && { mask: mask[0] }),
    prompt: values.prompt,
    ...wanted<'1024x1024'>(values),
  }),
  ask: async (request, { signal, began }) => {
    checkSize(request)
    return answerTo((await openai()).images.edit(request, { signal }), began)
  },
  show: (found, { prompt }) => <Pictures {...picturesOf(found, prompt)} />,
}

export const VARIATIONS: PictureTool<OpenAI.ImageCreateVariationParams> = {
  form: { given: 'one', sizes: SQUARES, submit: 'Make others like it' },
  requestOf: ({ image, ...values }, model) => ({
    model,
    image: image[0] as File,
    ...wanted<'1024x1024'>(values),
  }),
  ask: async (request, { signal, began }) => {
    checkSize(request)
    return answerTo((await openai()).images.createVariation(request, { signal }), began)
  },
  show: (found) => <Pictures {...picturesOf(found)} />,
}

export const SPEECH: Trying<SpeechValues, OpenAI.Audio.SpeechCreateParams, Blob> = {
  requestOf: ({ text, voice, format, speed }, model) => ({
    model,
    voice,
    input: text,
    response_format: format as 'wav',
    ...(speed && { speed: Number(speed) }),
  }),
  ask: async (request, { signal, began }) => {
    const { audio } = await openai()
    const answer = await answerTo(audio.speech.create(request, { signal }), began)
    return answer.blob().catch((failure) => {
      throw explained(failure)
    })
  },
  show: (sound, { response_format }) => <Player sound={sound} file={`speech.${response_format}`} />,
}

type Transcribe = OpenAI.Audio.TranscriptionCreateParamsNonStreaming
export const TRANSCRIPTION: RecordingTool<Transcribe> = {
  form: { language: true },
  requestOf: ({ recording, format, language, words }, model) => ({
    model,
    file: recording[0] as File,
    response_format: format as 'json',
    ...(language && { language }),
    ...(words && { prompt: words }),
  }),
  ask: async (request, { signal, began }) => {
    checkSize(request)
    const { audio } = await openai()
    return answerTo<Written>(audio.transcriptions.create(request, { signal }), began)
  },
  show: (found, { response_format }) => (
    <Transcript {...transcriptOf(found, String(response_format))} />
  ),
}

export const TRANSLATION: RecordingTool<OpenAI.Audio.TranslationCreateParams> = {
  form: { language: false },
  requestOf: ({ recording, format, words }, model) => ({
    model,
    file: recording[0] as File,
    response_format: format as 'json',
    ...(words && { prompt: words }),
  }),
  ask: async (request, { signal, began }) => {
    checkSize(request)
    const { audio } = await openai()
    return answerTo<Written>(audio.translations.create(request, { signal }), began)
  },
  show: (found, { response_format }) => (
    <Transcript {...transcriptOf(found, String(response_format))} />
  ),
}
