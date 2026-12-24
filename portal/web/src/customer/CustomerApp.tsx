import { lazy, Suspense } from 'react'
import { Route, Routes } from 'react-router'
import { PortalApp } from '../shared/PortalApp.tsx'
import { NotFound } from '../shared/ui/NotFound.view.tsx'
import { Loading } from '../shared/ui/Status.view.tsx'
import { HomePage } from './home/HomePage.tsx'
import { KeysPage } from './keys/KeysPage.tsx'
import { ModelsLink } from './ModelsLink.view.tsx'
import { UsagePage } from './usage/UsagePage.tsx'

/** Loaded when it is first opened, because the other pages don't need any of it. */
const PlaygroundPage = lazy(async () => {
  const { PlaygroundPage: Page } = await import('./playground/PlaygroundPage.tsx')
  return { default: Page }
})

const PLACES = [
  { to: '/', label: 'Home' },
  { to: '/playground', label: 'Playground' },
  { to: '/keys', label: 'Keys' },
  { to: '/usage', label: 'Usage' },
  { to: '/models', label: 'Models', outside: true },
] as const

export function CustomerApp() {
  return (
    <PortalApp places={PLACES} aside={<ModelsLink />}>
      <Suspense fallback={<Loading />}>
        <Routes>
          <Route index element={<HomePage />} />
          <Route path="playground/:slug?" element={<PlaygroundPage />} />
          <Route path="keys" element={<KeysPage />} />
          <Route path="usage" element={<UsagePage />} />
          <Route path="*" element={<NotFound />} />
        </Routes>
      </Suspense>
    </PortalApp>
  )
}
