import { QueryClientProvider } from '@tanstack/react-query'
import { StrictMode, useSyncExternalStore } from 'react'
import { createRoot } from 'react-dom/client'
import '@fontsource/barlow-semi-condensed/400.css'
import '@fontsource/barlow-semi-condensed/500.css'
import '@fontsource/barlow-semi-condensed/600.css'
import '@fontsource/michroma/latin-400.css'
import 'uplot/dist/uPlot.min.css'
import { queryClient } from './api/queryClient'
import { AdminPage } from './features/admin/AdminPage'
import { FilesPage } from './features/files/FilesPage'
import { LoginGate } from './features/login/Login'
import { FileTabs } from './features/workspace/FileTabs'
import { WorkspacePage } from './features/workspace/WorkspacePage'
import { ErrorBoundary } from './shared/ErrorBoundary'
import './styles.css'

function useHash() {
  return useSyncExternalStore(
    (notify) => {
      addEventListener('hashchange', notify)
      return () => removeEventListener('hashchange', notify)
    },
    () => location.hash,
  )
}

function App() {
  const hash = useHash()
  const id = /^#\/m\/([0-9a-f]{32})$/.exec(hash)?.[1]
  const admin = hash === '#/admin'
  const page = <ErrorBoundary key={id ?? String(admin)}>{id ? <WorkspacePage id={id} /> : admin ? <AdminPage /> : <FilesPage />}</ErrorBoundary>
  return id ? <div className="with-files"><FileTabs shown={id} /><div>{page}</div></div> : page
}

// The charts draw text on a canvas, which does not wait for web fonts by itself.
await document.fonts.load("500 12px 'Barlow Semi Condensed'").catch(() => {})

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <QueryClientProvider client={queryClient}>
      <LoginGate><App /></LoginGate>
    </QueryClientProvider>
  </StrictMode>,
)
