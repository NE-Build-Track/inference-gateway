import { type ReactNode, useState } from 'react'
import { dayOf } from '../time/time.model.ts'
import { Ready } from '../ui/Ready.tsx'
import { ConfirmKey } from './ConfirmKey.view.tsx'
import { KeyTable } from './KeyTable.view.tsx'
import { keyRows } from './keys.model.ts'
import { type KeyCalls, useCreateKey, useKeys, useRevokeKey, useRotateKey } from './keys.queries.ts'
import type { KeyRow } from './keys.types.ts'
import { NewKey } from './NewKey.view.tsx'
import { SecretDialog } from './SecretDialog.tsx'

type Open = { what: 'create' } | { what: 'rotate' | 'revoke'; key: KeyRow }
type StepProps = { calls: KeyCalls; onClose: () => void }
export type KeysProps = {
  calls: KeyCalls
  /** The place for the list. `onCreate` opens the form for a new key. */
  children: (list: ReactNode, onCreate: () => void) => ReactNode
}

/** Somebody's keys, and all that can be done with them. */
export function Keys({ calls, children }: KeysProps) {
  const keys = useKeys(calls)
  const [open, setOpen] = useState<Open | null>(null)
  const step = { calls, onClose: () => setOpen(null) }
  const list = (
    <Ready query={keys}>
      {(found) => (
        <KeyTable
          keys={keyRows(found, Date.now() / 1000)}
          onAction={(what, key) => setOpen({ what, key })}
        />
      )}
    </Ready>
  )
  return (
    <>
      {children(list, () => setOpen({ what: 'create' }))}
      {open?.what === 'create' && <Creating {...step} />}
      {open?.what === 'rotate' && <Rotating {...step} of={open.key} />}
      {open?.what === 'revoke' && <Revoking {...step} of={open.key} />}
    </>
  )
}

function Creating({ calls, onClose }: StepProps) {
  const create = useCreateKey(calls)
  if (create.data) return <SecretDialog secret={create.data.secret} onClose={onClose} />
  return (
    <NewKey
      today={dayOf(Date.now() / 1000)}
      busy={create.isPending}
      problem={create.error?.message ?? null}
      onSubmit={(values) => create.mutate(values)}
      onClose={onClose}
    />
  )
}

function Rotating({ calls, of, onClose }: StepProps & { of: KeyRow }) {
  const rotate = useRotateKey(calls)
  if (rotate.data) return <SecretDialog secret={rotate.data.secret} onClose={onClose} />
  return (
    <ConfirmKey
      action="rotate"
      name={of.name}
      busy={rotate.isPending}
      problem={rotate.error?.message ?? null}
      onConfirm={() => rotate.mutate(of.id)}
      onClose={onClose}
    />
  )
}

function Revoking({ calls, of, onClose }: StepProps & { of: KeyRow }) {
  const revoke = useRevokeKey(calls)
  return (
    <ConfirmKey
      action="revoke"
      name={of.name}
      busy={revoke.isPending}
      problem={revoke.error?.message ?? null}
      onConfirm={() => revoke.mutate(of.id, { onSuccess: onClose })}
      onClose={onClose}
    />
  )
}
