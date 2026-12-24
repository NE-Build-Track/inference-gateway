import { Link } from 'react-router'
import type { ToolGroup } from './playground.types.ts'

/** Every endpoint of each SDK. */
export function ToolList({ groups }: { groups: readonly ToolGroup[] }) {
  return (
    <nav aria-label="Endpoints" className="tools">
      {groups.map((group) => (
        <section key={group.sdk} aria-label={group.sdk}>
          <h2>{group.sdk}</h2>
          <ul>
            {group.tools.map((tool) => (
              <li key={tool.to}>
                <Link to={tool.to} aria-current={tool.current ? 'page' : undefined}>
                  {tool.name}
                  {!tool.ready && <span className="hint"> no model yet</span>}
                </Link>
              </li>
            ))}
          </ul>
        </section>
      ))}
    </nav>
  )
}
