/** Said while a whole page waits for its data. */
export function Loading() {
  return (
    <p role="status" className="loading">
      Loading
    </p>
  )
}

export type ProblemProps = { message: string; onRetry: () => void }

/** Shown in place of a page whose data didn't come. */
export function Problem({ message, onRetry }: ProblemProps) {
  return (
    <div className="notice">
      <p role="alert">{message}</p>
      <button type="button" onClick={onRetry}>
        Try again
      </button>
    </div>
  )
}
