import { Title } from './Title.view.tsx'

export type PageHeadProps = { title: string; action?: string; onAction?: () => void }

/** A page's heading, its name in the browser's tab, and the one thing to do there, if any. */
export function PageHead({ title, action, onAction }: PageHeadProps) {
  return (
    <div className="page-head">
      <Title>{title}</Title>
      <h1>{title}</h1>
      {action && (
        <button type="button" onClick={onAction}>
          {action}
        </button>
      )}
    </div>
  )
}
