import { Dialog } from '../ui/Dialog.view.tsx'
import type { SecretProps } from './keys.types.ts'

export function Secret({ secret, copied, onCopy, onClose }: SecretProps) {
  return (
    <Dialog title="Copy the new key now" onClose={onClose}>
      <p>This is the only time it is shown. Nobody can look it up later.</p>
      <p>
        <code className="secret" translate="no">
          {secret}
        </code>
      </p>
      <p role="status">{copied}</p>
      <div className="actions">
        <button type="button" className="second" onClick={onCopy}>
          Copy
        </button>
        <button type="button" onClick={onClose}>
          I have it
        </button>
      </div>
    </Dialog>
  )
}
