import { QueryClientProvider } from '@tanstack/react-query'
import { lazy, StrictMode, Suspense, useSyncExternalStore } from 'react'
import { createRoot } from 'react-dom/client'
import '@fontsource/barlow-semi-condensed/400.css'
import '@fontsource/barlow-semi-condensed/500.css'
import '@fontsource/barlow-semi-condensed/600.css'
import '@fontsource/michroma/latin-400.css'
import 'uplot/dist/uPlot.min.css'
import { queryClient } from './api/queryClient'
import { readAdmin } from './features/admin/AdminFrame'
import { AdminPage } from './features/admin/AdminPage'
import { CostsPage } from './features/admin/CostsPage'
import { PricesPage } from './features/admin/PricesPage'
import { DatabasesPage } from './features/databases/DatabasesPage'
import { FeedbackDialog } from './features/feedback/FeedbackDialog'
import { FeedbackPage } from './features/feedback/FeedbackPage'
import { readFeedback } from './features/feedback/feedback'
import { reportCrash } from './features/feedback/state'
import { FilesPage } from './features/files/FilesPage'
import { LoginGate } from './features/login/Login'
import { AboutDialog } from './features/account/About'
import { AiTokenDialog } from './features/account/AiToken'
import { readGithub } from './features/account/github'
import { GithubReturn } from './features/account/GithubReturn'
import { MyTokensDialog } from './features/account/MyTokens'
import { readTeam } from './features/teams/state'
import { TeamPage } from './features/teams/TeamPage'
import { TeamWindow } from './features/teams/TeamWindow'
import { FileTabs } from './features/workspace/FileTabs'
import { ForAdmins, JoinSpace } from './features/spaces/Access'
import { readPlace } from './features/spaces/spaces'
import { readAddress } from './features/workspace/openFiles'
import { WorkspacePage } from './features/workspace/WorkspacePage'
import { ErrorBoundary } from './shared/ErrorBoundary'
import { Spinner } from './shared/ui'
import './styles.css'

const ManualPage = lazy(() => import('./features/manual/ManualPage'))
const DeveloperPage = lazy(() => import('./features/manual/DeveloperPage'))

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
  const { id, live } = readAddress(hash) ?? { live: false }
  const admin = readAdmin(hash), databases = /^#\/databases(?:\?(.*))?$/.exec(hash)
  const place = readPlace(hash), feedback = readFeedback(hash), team = readTeam(hash), files = !id && !admin && !databases && !feedback && !team
  const [, text, section] = /^#\/(manual|developer)(?:\/([\w-]+))?$/.exec(hash) ?? []
  if (text) return <ErrorBoundary key={text} report={reportCrash}><Suspense fallback={<div className="center"><Spinner label="Loading" /></div>}>{text === 'manual' ? <ManualPage section={section} /> : <ForAdmins><DeveloperPage section={section} /></ForAdmins>}</Suspense></ErrorBoundary>
  if (place?.join) return <ErrorBoundary key="join" report={reportCrash}><JoinSpace id={place.space} link={place.join} /></ErrorBoundary>
  const page = <ErrorBoundary key={id ?? (admin ? 'admin' : databases ? 'databases' : feedback ? 'feedback' : team ? 'team' : 'files')} report={reportCrash}>{id ? <WorkspacePage id={id} live={live} /> : admin ? (admin === 'costs' ? <CostsPage /> : admin === 'prices' ? <PricesPage /> : <AdminPage />) : databases ? <DatabasesPage query={databases[1] ?? ''} /> : feedback ? <FeedbackPage {...feedback} /> : team ? <TeamPage id={team} /> : <FilesPage at={place} />}</ErrorBoundary>
  return id || files ? <div className="with-files"><FileTabs shown={id ?? null} /><div>{page}</div></div> : page
}

// The charts draw text on a canvas, which does not wait for web fonts by itself.
await document.fonts.load("500 12px 'Barlow Semi Condensed'").catch(() => {})

const github = readGithub(location)

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <QueryClientProvider client={queryClient}>
      {github ? <GithubReturn answer={github} /> : <LoginGate><App /><FeedbackDialog /><TeamWindow /><AiTokenDialog /><MyTokensDialog /><AboutDialog /></LoginGate>}
    </QueryClientProvider>
  </StrictMode>,
)
