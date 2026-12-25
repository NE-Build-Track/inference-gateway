import { useEffect, useRef, useState } from 'react'
import { useRun } from '../run/run.queries.ts'
import { hold } from './call.ts'
import type { Call, CallRequest, Conversation, Handset } from './voice.types.ts'

/** Holds one call at a time. */
export function useCall(): Call {
  const context = useRef<AudioContext>(null)
  const handset = useRef<Handset>(null)
  const run = useRun<CallRequest, Conversation>((request, progress) =>
    hold(request, context.current as AudioContext, progress, (given) => {
      handset.current = given
    }),
  )
  return {
    ...run,
    start: (request) => {
      // A browser plays sound only if a click has started it.
      context.current = new AudioContext()
      run.start(request)
    },
    say: (text) => handset.current?.say(text),
    mute: (muted) => handset.current?.mute(muted),
  }
}

/** Whole seconds since this began to be shown. */
export function useSeconds(): number {
  const [seconds, setSeconds] = useState(0)
  useEffect(() => {
    const from = performance.now()
    const ticking = setInterval(
      () => setSeconds(Math.floor((performance.now() - from) / 1000)),
      250,
    )
    return () => clearInterval(ticking)
  }, [])
  return seconds
}
