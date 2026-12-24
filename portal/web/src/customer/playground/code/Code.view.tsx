import type { Sample } from './code.types.ts'

/** The request that was just made, for a customer's own program. */
export function Code({ samples }: { samples: readonly Sample[] }) {
  return (
    <section className="code-samples" aria-label="Code for this request">
      {samples.map((sample) => (
        <details key={sample.name} name="playground-code">
          <summary>{sample.name}</summary>
          {/* biome-ignore lint/a11y/noNoninteractiveTabindex: Safari can't scroll it otherwise. */}
          <pre translate="no" tabIndex={0}>
            <code>{sample.code}</code>
          </pre>
        </details>
      ))}
    </section>
  )
}
