import { Route, Routes } from 'react-router'
import { PortalApp } from '../shared/PortalApp.tsx'
import { NotFound } from '../shared/ui/NotFound.view.tsx'
import { HomePage } from './home/HomePage.tsx'
import { KeysPage } from './keys/KeysPage.tsx'
import { ModelsLink } from './ModelsLink.view.tsx'
import { UsagePage } from './usage/UsagePage.tsx'

const PLACES = [
  { to: '/', label: 'Home' },
  { to: '/keys', label: 'Keys' },
  { to: '/usage', label: 'Usage' },
  { to: '/models', label: 'Models', outside: true },
] as const

export function CustomerApp() {
  return (
    <PortalApp places={PLACES} aside={<ModelsLink />}>
      <Routes>
        <Route index element={<HomePage />} />
        <Route path="keys" element={<KeysPage />} />
        <Route path="usage" element={<UsagePage />} />
        <Route path="*" element={<NotFound />} />
      </Routes>
    </PortalApp>
  )
}
