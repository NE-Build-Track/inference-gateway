import { ApiError } from '../../../api/request.ts'
import capture from './capture.worklet.ts?worker&url'
import { packer, RATE, unpacked } from './voice.model.ts'

const REFUSED =
  "The microphone can't be used. Allow it in your browser, or start the call without it"

const NO_SOUND =
  'Your browser found nothing to play sound with, so it hears nothing either. ' +
  'Connect headphones or speakers, or start the call without the microphone'
const START_SECONDS = 3

/** Some browsers never start their sound without a device to play it, and don't say so. */
async function starts(context: AudioContext): Promise<boolean> {
  let late: ReturnType<typeof setTimeout> | undefined
  const waited = new Promise<void>((resolve) => {
    late = setTimeout(resolve, START_SECONDS * 1000)
  })
  await Promise.race([context.resume(), waited])
  clearTimeout(late)
  return context.state === 'running'
}

export type Microphone = { mute: (muted: boolean) => void; stop: () => void }

/** Hands on what the microphone hears. The browser asks the person first. */
export async function listen(
  context: AudioContext,
  send: (sound: string) => void,
): Promise<Microphone> {
  if (!(await starts(context))) throw new ApiError(0, NO_SOUND)
  let stream: MediaStream
  try {
    const audio = { echoCancellation: true, noiseSuppression: true, autoGainControl: true }
    stream = await navigator.mediaDevices.getUserMedia({ audio })
  } catch {
    throw new ApiError(0, REFUSED)
  }
  const stop = () => {
    for (const track of stream.getTracks()) track.stop()
  }
  try {
    await context.audioWorklet.addModule(capture)
  } catch (failure) {
    stop()
    throw failure
  }
  const ear = new AudioWorkletNode(context, 'capture')
  const pack = packer(context.sampleRate, send)
  ear.port.onmessage = ({ data }: MessageEvent<Float32Array>) => pack(data)
  // It gives out only silence. A browser runs what leads to the speaker.
  context.createMediaStreamSource(stream).connect(ear).connect(context.destination)
  return {
    stop,
    mute: (muted) => {
      for (const track of stream.getTracks()) track.enabled = !muted
    },
  }
}

/** How much of an answer was heard before it was cut short. */
export type Heard = { item_id: string; audio_end_ms: number }

export type Speaker = {
  play: (itemId: string, sound: string) => void
  /** Stops at once. */
  hush: () => Heard | null
}

/** Plays pieces of sound, one after the other. */
export function speaker(context: AudioContext): Speaker {
  const playing = new Set<AudioBufferSourceNode>()
  let answer = { id: '', from: 0 }
  let end = 0
  return {
    play: (id, sound) => {
      const samples = unpacked(sound)
      if (samples.length === 0) return
      const buffer = new AudioBuffer({ length: samples.length, sampleRate: RATE })
      buffer.copyToChannel(samples, 0)
      const source = new AudioBufferSourceNode(context, { buffer })
      source.connect(context.destination)
      // A moment's delay before the first piece leaves time for the next to arrive.
      const from = end > context.currentTime ? end : context.currentTime + 0.1
      if (answer.id !== id) answer = { id, from }
      source.start(from)
      end = from + buffer.duration
      playing.add(source)
      source.onended = () => playing.delete(source)
    },
    hush: () => {
      if (playing.size === 0) return null
      for (const source of playing) source.stop()
      playing.clear()
      end = 0
      const heard = Math.max(0, context.currentTime - answer.from)
      return { item_id: answer.id, audio_end_ms: Math.round(heard * 1000) }
    },
  }
}
