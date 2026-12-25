import type { MouseEvent } from 'react'
import { Link } from 'react-router'
import type { ToolGroup } from './playground.types.ts'

/** Where the list is folded, it closes once an endpoint is picked. Elsewhere this does nothing. */
function fold(event: MouseEvent<HTMLElement>) {
  const list = event.currentTarget.closest('details')
  list?.removeAttribute('open')
  list?.querySelector('summary')?.focus()
}

/** Every endpoint of each SDK. It is folded on a phone, and always open beside the page. */
export function ToolList({ groups }: { groups: readonly ToolGroup[] }) {
  return (
    <nav aria-label="Endpoints">
      <details className="tools">
        <summary>All endpoints</summary>
        {groups.map((group) => (
          <section key={group.name} aria-label={group.name}>
            <h2>{group.name}</h2>
            <ul>
              {group.tools.map((tool) => (
                <li key={tool.to}>
                  <Link
                    to={tool.to}
                    aria-current={tool.current ? 'page' : undefined}
                    onClick={fold}
                  >
                    {tool.name}
                    {!tool.ready && <span className="hint"> no model yet</span>}
                  </Link>
                </li>
              ))}
            </ul>
          </section>
        ))}
      </details>
    </nav>
  )
}
