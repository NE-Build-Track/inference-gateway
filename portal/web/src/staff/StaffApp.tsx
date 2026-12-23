import { Route, Routes } from 'react-router'
import { PortalApp } from '../shared/PortalApp.tsx'
import { NotFound } from '../shared/ui/NotFound.view.tsx'
import { Overview } from './Overview.view.tsx'

const PLACES = [{ to: '/', label: 'Overview' }] as const

export function StaffApp() {
  return (
    <PortalApp places={PLACES}>
      <Routes>
        <Route index element={<Overview />} />
        <Route path="*" element={<NotFound />} />
      </Routes>
    </PortalApp>
  )
}
