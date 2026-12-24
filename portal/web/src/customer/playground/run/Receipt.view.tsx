import type { ReceiptProps } from './run.types.ts'

/** What a request took, in one line. */
export function Receipt({ time, used, charge, stopped }: ReceiptProps) {
  return (
    <p role="status" className="receipt">
      {stopped && <span>You stopped it</span>}
      <span>{time}</span>
      {used && <span>{used}</span>}
      <span>{charge ?? 'Working out the charge'}</span>
    </p>
  )
}
