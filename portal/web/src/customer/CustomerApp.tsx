import { Route, Routes } from 'react-router'
import { PortalApp } from '../shared/PortalApp.tsx'
import { NotFound } from '../shared/ui/NotFound.view.tsx'
import { Home } from './Home.view.tsx'

const PLACES = [{ to: '/', label: 'Home' }] as const

export function CustomerApp() {
  return (
    <PortalApp places={PLACES}>
      <Routes>
        <Route index element={<Home />} />
        <Route path="*" element={<NotFound />} />
      </Routes>
    </PortalApp>
  )
}
