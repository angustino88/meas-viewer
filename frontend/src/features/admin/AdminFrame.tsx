import type { ReactNode } from 'react'
import { api } from '../../api/client'
import { useTitle } from '../../shared/title'
import { Icon, ThemeButton } from '../../shared/ui'
import { UserMenu } from '../account/UserMenu'
import { FeedbackButton } from '../feedback/FeedbackButton'
import { UndoBar } from '../files/Trash'
import { useMe } from '../login/Login'
import { Brand } from '../spaces/Brand'
import { Asking } from '../teams/Asking'
import { useNewTeams } from '../teams/state'

const PAGES = { overview: ['Overview', '#/admin'], costs: ['Costs', '#/admin/costs'], prices: ['Prices', '#/admin/prices'] } as const
export type AdminPageName = keyof typeof PAGES
export const readAdmin = (hash: string): AdminPageName | null => (Object.keys(PAGES) as AdminPageName[]).find((x) => PAGES[x][1] === hash) ?? null

/** People who want to create a team. */
export const NewTeams = () => <Asking title="Requests for new teams" rows={useNewTeams().data ?? []} yes="Approve" answer={api.answerNewTeam} />

/** What all pages for administrators have: the way between them, and `tools` beside it */
export function AdminFrame({ page, old = false, tools, children }: { page: AdminPageName; old?: boolean; tools?: ReactNode; children: ReactNode }) {
  const admin = useMe().data?.user?.role === 'admin' // others can type the addresses of these pages too
  useTitle(page === 'overview' ? 'Administration' : PAGES[page][0])
  return (
    <div className="files admin">
      <header className="appbar">
        <Brand />
        <span className="spacer" />
        <FeedbackButton />
        <ThemeButton />
        <UserMenu />
      </header>
      <main className={old ? 'old' : ''}>
        <div className="files-head">
          <button type="button" onClick={() => { location.hash = '#/' }}><Icon name="back" /> All files</button>
          <h2>Administration</h2>
          {admin && <div className="segmented" role="group" aria-label="Pages">{(Object.keys(PAGES) as AdminPageName[]).map((x) => <button key={x} type="button" aria-pressed={x === page} onClick={() => { location.hash = PAGES[x][1] }}>{PAGES[x][0]}</button>)}</div>}
          {tools}
        </div>
        {children}
      </main>
      <UndoBar />
    </div>
  )
}
