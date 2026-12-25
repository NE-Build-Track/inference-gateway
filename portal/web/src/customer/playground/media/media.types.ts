import type { OpenAI } from 'openai'
import type { FormState, Trying } from '../run/run.types.ts'

export type PictureValues = {
  prompt: string
  size: string
  many: string
  image: File[]
  mask: File[]
}

export type PictureFormOptions = {
  submit: string
  /** The box for words, and what it holds at first. Left out where the endpoint takes no words. */
  words?: { label: string; example: string }
  /** How many pictures of their own the person gives. */
  given: 'none' | 'one' | 'several'
  sizes: readonly { value: string; label: string }[]
}

export type PictureTool<Request extends object> = Trying<
  PictureValues,
  Request,
  OpenAI.ImagesResponse
> & { form: PictureFormOptions }

export type PictureFormProps = PictureFormOptions & FormState<PictureValues>

export type PicturesProps = { pictures: { src: string; alt: string; file: string }[] }

export type SpeechValues = Record<'text' | 'voice' | 'format' | 'speed', string>
export type SpeechFormProps = FormState<SpeechValues>

export type RecordingValues = Record<'format' | 'language' | 'words', string> & {
  recording: File[]
}

export type RecordingTool<Request extends object> = Trying<RecordingValues, Request, Written> & {
  /** Asks which language is spoken. A translation finds that out by itself. */
  form: { language: boolean }
}

export type RecordingFormProps = { language: boolean } & FormState<RecordingValues>

/** Subtitles arrive as a text. */
export type Written = OpenAI.Audio.Transcription | OpenAI.Audio.TranscriptionVerbose | string

export type TranscriptProps = {
  text: string
  /** Set where the person asked for the times too. */
  timed: {
    facts: { name: string; value: string }[]
    parts: { key: number; from: string; to: string; text: string }[]
  } | null
  /** Set for subtitles, which a video player takes as a file. */
  file: { name: string; href: string } | null
}
