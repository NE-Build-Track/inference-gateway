import { Link } from 'react-router'
import type { ConnectProps } from './home.types.ts'

export function Connect({ samples }: ConnectProps) {
  return (
    <>
      <p>
        <Link to="/keys">Create a key</Link>, and put it in one of these in place of “your key”.{' '}
        <Link to="/playground">The playground</Link> shows which models work with each endpoint, and
        gives code for all of them.
      </p>
      <div>
        {samples.map((sample, place) => (
          <details key={sample.name} name="sample" open={place === 0}>
            <summary>{sample.name}</summary>
            {/* biome-ignore lint/a11y/noNoninteractiveTabindex: Safari can't scroll it otherwise. */}
            <pre translate="no" tabIndex={0}>
              <code>{sample.code}</code>
            </pre>
          </details>
        ))}
      </div>
      <p className="hint">
        The SDKs' own retries are off here, because a retry can be a second request that you pay
        for.
      </p>
    </>
  )
}
