import { useState } from 'react'
import { Secret } from './Secret.view.tsx'

export type SecretDialogProps = { secret: string; onClose: () => void }

/** Shows a new key's secret once. It is kept nowhere else. */
export function SecretDialog({ secret, onClose }: SecretDialogProps) {
  const [copied, setCopied] = useState<string | null>(null)
  const copy = () =>
    navigator.clipboard.writeText(secret).then(
      () => setCopied('Copied'),
      () => setCopied("Your browser didn't allow it. Select the key and copy it yourself"),
    )
  return <Secret secret={secret} copied={copied} onCopy={copy} onClose={onClose} />
}
