import type { OpenAI } from 'openai'
import { ApiError } from '../../../api/request.ts'
import { filesIn } from '../run/run.model.ts'
import type { PicturesProps, TranscriptProps, Written } from './media.types.ts'

/** The gateway takes 8 MiB, which leaves some room for the rest of the form. */
const MOST = 8_000_000

/** Fails before a long upload that the gateway would refuse. */
export function checkSize(request: object): void {
  const size = filesIn(request).reduce((sum, file) => sum + file.size, 0)
  if (size <= MOST) return
  const digits = { maximumFractionDigits: 1 }
  const given = (Math.ceil(size / 100_000) / 10).toLocaleString(undefined, digits)
  throw new ApiError(0, `That is ${given} MB. The most is 8 MB, for all files together`)
}

/** The format of a picture, from how its data begins. */
const KINDS = [
  ['/9j/', 'jpeg'],
  ['UklGR', 'webp'],
] as const

export function picturesOf({ data = [] }: OpenAI.ImagesResponse, prompt = ''): PicturesProps {
  const made = data.flatMap(({ b64_json }) => b64_json ?? [])
  return {
    pictures: made.map((picture, place) => {
      const kind = KINDS.find(([start]) => picture.startsWith(start))?.[1] ?? 'png'
      const name = made.length > 1 ? `Picture ${place + 1} of ${made.length}` : 'The picture'
      return {
        src: `data:image/${kind};base64,${picture}`,
        alt: prompt ? `${name}, made from: ${prompt}` : name,
        file: `picture-${place + 1}.${kind}`,
      }
    }),
  }
}

/** Such as 1:02:03.4. */
function clock(seconds: number): string {
  const tenths = Math.round(seconds * 10)
  const [hours, minutes] = [Math.floor(tenths / 36_000), Math.floor(tenths / 600) % 60]
  const rest = ((tenths % 600) / 10).toFixed(1).padStart(4, '0')
  return hours ? `${hours}:${String(minutes).padStart(2, '0')}:${rest}` : `${minutes}:${rest}`
}

/** What a recording says, from an answer in any of the formats. */
export function transcriptOf(found: Written, format: string): TranscriptProps {
  if (typeof found === 'string') {
    const href = `data:text/plain;charset=utf-8,${encodeURIComponent(found)}`
    return { text: found, timed: null, file: { name: `subtitles.${format}`, href } }
  }
  if (!('duration' in found)) return { text: found.text, timed: null, file: null }
  // Without its parts, the whole of it is one.
  const whole = { start: 0, end: found.duration, text: found.text }
  const parts = found.segments ?? (found.text ? [whole] : [])
  const language = found.language.charAt(0).toUpperCase() + found.language.slice(1)
  return {
    text: found.text,
    file: null,
    timed: {
      facts: [
        { name: 'Length', value: clock(found.duration) },
        ...(language ? [{ name: 'Language', value: language }] : []),
      ],
      parts: parts.map(({ start, end, text }, key) => ({
        key,
        from: clock(start),
        to: clock(end),
        text,
      })),
    },
  }
}
