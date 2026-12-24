import { Route, Routes } from 'react-router'
import { PortalApp } from '../shared/PortalApp.tsx'
import { NotFound } from '../shared/ui/NotFound.view.tsx'
import { ChangesPage } from './changes/ChangesPage.tsx'
import { NetworkPage } from './network/NetworkPage.tsx'
import { OverviewPage } from './overview/OverviewPage.tsx'
import { PricesPage } from './prices/PricesPage.tsx'
import { RequestPage } from './requests/RequestPage.tsx'
import { RequestsPage } from './requests/RequestsPage.tsx'
import { UserPage } from './users/UserPage.tsx'
import { UsersPage } from './users/UsersPage.tsx'

const PLACES = [
  { to: '/', label: 'Overview' },
  { to: '/users', label: 'Users' },
  { to: '/requests', label: 'Requests' },
  { to: '/prices', label: 'Prices' },
  { to: '/network', label: 'Network' },
  { to: '/changes', label: 'Change log' },
] as const

export function StaffApp() {
  return (
    <PortalApp places={PLACES}>
      <Routes>
        <Route index element={<OverviewPage />} />
        <Route path="users" element={<UsersPage />} />
        <Route path="users/:id" element={<UserPage />} />
        <Route path="requests" element={<RequestsPage />} />
        <Route path="requests/:id" element={<RequestPage />} />
        <Route path="prices" element={<PricesPage />} />
        <Route path="network" element={<NetworkPage />} />
        <Route path="changes" element={<ChangesPage />} />
        <Route path="*" element={<NotFound />} />
      </Routes>
    </PortalApp>
  )
}
