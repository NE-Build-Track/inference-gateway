import { Facts } from '../../shared/ui/Facts.view.tsx'
import { Warning } from '../../shared/ui/Warning.view.tsx'
import type { AllowanceProps } from './network.types.ts'

export function Allowance({ facts, warning }: AllowanceProps) {
  return (
    <>
      {warning && <Warning message={warning} />}
      <Facts facts={facts} big />
      <p className="hint">
        Every customer's request is paid from this. Spending shows up a little late.
      </p>
    </>
  )
}
