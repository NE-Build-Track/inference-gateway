import { useState } from 'react'
import type { Offer } from '../playground.types.ts'
import { Live } from './Live.view.tsx'
import { clock, costOf, STATES } from './voice.model.ts'
import { useSeconds } from './voice.queries.ts'
import type { Call, Conversation } from './voice.types.ts'

export type LiveCallProps = { call: Call; state: Conversation['state']; offer: Offer }

export function LiveCall({ call, state, offer }: LiveCallProps) {
  const seconds = useSeconds()
  const open = state !== 'connecting'
  const [muted, setMuted] = useState(false)
  // Another model may be chosen meanwhile, for the next call.
  const [{ minute, currency }] = useState(offer)
  return (
    <Live
      open={open}
      state={STATES[state]}
      time={clock(seconds)}
      cost={open ? costOf(seconds, minute, currency) : null}
      microphone={call.sent?.microphone ?? false}
      muted={muted}
      onMute={() => {
        call.mute(!muted)
        setMuted(!muted)
      }}
      onHangUp={call.stop}
      onSay={({ message }) => message && call.say(message)}
    />
  )
}
