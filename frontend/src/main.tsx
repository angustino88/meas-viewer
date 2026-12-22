import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { StrictMode, useSyncExternalStore } from 'react'
import { createRoot } from 'react-dom/client'
import '@fontsource/barlow-semi-condensed/400.css'
import '@fontsource/barlow-semi-condensed/500.css'
import '@fontsource/barlow-semi-condensed/600.css'
import 'uplot/dist/uPlot.min.css'
import { ApiError } from './api/client'
import { FilesPage } from './features/files/FilesPage'
import { LoginGate } from './features/login/Login'
import { WorkspacePage } from './features/workspace/WorkspacePage'
import './styles.css'

const client = new QueryClient({
  defaultOptions: {
    queries: {
      refetchOnWindowFocus: false,
      gcTime: 60_000, // chart data is large, so unused viewports leave memory soon
      retry: (count, error) => count < 2 && !(error instanceof ApiError && error.status >= 400 && error.status < 500),
    },
  },
})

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
  const id = /^#\/m\/([0-9a-f]{32})$/.exec(useHash())?.[1]
  return id ? <WorkspacePage key={id} id={id} /> : <FilesPage />
}

// The charts draw text on a canvas, which does not wait for web fonts by itself.
await document.fonts.load("500 12px 'Barlow Semi Condensed'").catch(() => {})

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <QueryClientProvider client={client}>
      <LoginGate><App /></LoginGate>
    </QueryClientProvider>
  </StrictMode>,
)
