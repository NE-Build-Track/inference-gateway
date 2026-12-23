import { Route, Routes } from 'react-router'
import { PortalApp } from '../shared/PortalApp.tsx'
import { NotFound } from '../shared/ui/NotFound.view.tsx'
import { Overview } from './Overview.view.tsx'
import { UserPage } from './users/UserPage.tsx'
import { UsersPage } from './users/UsersPage.tsx'

const PLACES = [
  { to: '/', label: 'Overview' },
  { to: '/users', label: 'Users' },
] as const

export function StaffApp() {
  return (
    <PortalApp places={PLACES}>
      <Routes>
        <Route index element={<Overview />} />
        <Route path="users" element={<UsersPage />} />
        <Route path="users/:id" element={<UserPage />} />
        <Route path="*" element={<NotFound />} />
      </Routes>
    </PortalApp>
  )
}
