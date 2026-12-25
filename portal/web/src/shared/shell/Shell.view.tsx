import { NavLink } from 'react-router'
import { Logo } from '../ui/Logo.view.tsx'
import type { ShellProps } from './shell.types.ts'

export function Shell({ person, places, onSignOut, children }: ShellProps) {
  return (
    <div className="shell">
      <a href="#main" className="skip">
        Skip to the page
      </a>
      <header>
        <Logo />
        <nav aria-label="Main">
          <ul>
            {places.map((place) => (
              <li key={place.to}>
                <NavLink
                  to={place.to}
                  end={place.to === '/'}
                  reloadDocument={place.outside ?? false}
                >
                  {place.label}
                </NavLink>
              </li>
            ))}
          </ul>
        </nav>
        <div className="person">
          <span>{person}</span>
          <button type="button" className="quiet" onClick={onSignOut}>
            Sign out
          </button>
        </div>
      </header>
      <main id="main" tabIndex={-1}>
        {children}
      </main>
    </div>
  )
}
