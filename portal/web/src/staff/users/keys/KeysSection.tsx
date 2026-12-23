import { useState } from 'react'
import { ConfirmKey } from '../../../shared/keys/ConfirmKey.view.tsx'
import { KeyTable } from '../../../shared/keys/KeyTable.view.tsx'
import { keyRows } from '../../../shared/keys/keys.model.ts'
import type { KeyRow } from '../../../shared/keys/keys.types.ts'
import { NewKey } from '../../../shared/keys/NewKey.view.tsx'
import { SecretDialog } from '../../../shared/keys/SecretDialog.tsx'
import { dayOf } from '../../../shared/time/time.model.ts'
import { Ready } from '../../../shared/ui/Ready.tsx'
import { Section } from '../../../shared/ui/Section.view.tsx'
import { useCreateKey, useKeys, useRevokeKey, useRotateKey } from './keys.queries.ts'

type Open = { what: 'create' } | { what: 'rotate' | 'revoke'; key: KeyRow }
type StepProps = { onClose: () => void }

export function KeysSection({ user }: { user: string }) {
  const keys = useKeys(user)
  const [open, setOpen] = useState<Open | null>(null)
  const onClose = () => setOpen(null)
  return (
    <Section title="Keys" action="Create a key" onAction={() => setOpen({ what: 'create' })}>
      <Ready query={keys}>
        {(found) => (
          <KeyTable
            keys={keyRows(found, Date.now() / 1000)}
            onAction={(what, key) => setOpen({ what, key })}
          />
        )}
      </Ready>
      {open?.what === 'create' && <Creating user={user} onClose={onClose} />}
      {open?.what === 'rotate' && <Rotating of={open.key} onClose={onClose} />}
      {open?.what === 'revoke' && <Revoking of={open.key} onClose={onClose} />}
    </Section>
  )
}

function Creating({ user, onClose }: StepProps & { user: string }) {
  const create = useCreateKey(user)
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

function Rotating({ of, onClose }: StepProps & { of: KeyRow }) {
  const rotate = useRotateKey()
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

function Revoking({ of, onClose }: StepProps & { of: KeyRow }) {
  const revoke = useRevokeKey()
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
