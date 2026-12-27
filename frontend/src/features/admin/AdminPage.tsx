import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { type ReactNode, useState } from 'react'
import { api } from '../../api/client'
import type { AiReport, PersonRow, Report, UserRole, WorkspaceRow } from '../../api/types'
import { download } from '../../shared/download'
import { formatBytes, formatCount } from '../../shared/format'
import { printPage } from '../../shared/print'
import { useTitle } from '../../shared/title'
import { Icon, Notice, Spinner, ThemeButton } from '../../shared/ui'
import { csvText } from '../analysis/busTable'
import { FeedbackButton } from '../feedback/FeedbackButton'
import { refreshFiles, UndoBar, useUndo } from '../files/Trash'
import { useMe } from '../login/Login'
import { UserMenu } from '../account/UserMenu'
import { LIMIT, ROLES } from '../membership/membership'
import { useMembership } from '../membership/state'
import { Brand } from '../spaces/Brand'
import { SpaceDialog } from '../spaces/SpaceDialog'
import { choose, placeAddress } from '../spaces/spaces'
import { AiBars, DayChart, SizeBars, UploadBars } from './charts'
import { aiTable, calendar, diskPercent, formatDay, hints, inUse, isEmptyFirst, largest, mostAi, mostUploads, peopleTable, type SortBy, sortSpaces, spacesTable, suggestionRows, tokensOf, totalOf, USES } from './report'
import { MailState } from './MailState'
import { MembershipRequests } from './MembershipRequests'
import { ChangesDialog, RolesDialog } from './RolesDialog'

const PERIODS = [7, 30, 90, 365]
const date = (text: string) => new Date(text).toLocaleDateString('en-GB', { dateStyle: 'medium' })
const save = (name: string, rows: Parameters<typeof csvText>[0]) => download(new Blob([csvText(rows)], { type: 'text/csv' }), `${name}_${new Date().toISOString().slice(0, 10)}.csv`)

/** For administrators: a report about all workspaces and people, and the roles. */
export function AdminPage() {
  const [days, setDays] = useState(30)
  const report = useQuery({ queryKey: ['report', days], queryFn: () => api.report(days), refetchInterval: 60_000, placeholderData: keepPreviousData, staleTime: 0 })
  useTitle('Administration')
  return (
    <div className="files admin">
      <header className="appbar">
        <Brand />
        <span className="spacer" />
        <FeedbackButton />
        <ThemeButton />
        <UserMenu />
      </header>
      <main className={report.isPlaceholderData ? 'old' : ''}>
        <div className="files-head">
          <button type="button" onClick={() => { location.hash = '#/' }}><Icon name="back" /> All files</button>
          <h2>Administration</h2>
          <label className="inline">Time
            <select value={days} onChange={(e) => setDays(Number(e.target.value))}>{PERIODS.map((n) => <option key={n} value={n}>Last {n} days</option>)}</select>
          </label>
          <button type="button" title="What users have reported and asked for" onClick={() => { location.hash = '#/feedback/board' }}><Icon name="columns" /> Feedback board</button>
          <span className="spacer" />
          <span className="muted small printed">{new Date().toLocaleString('en-GB', { dateStyle: 'medium', timeStyle: 'short' })}</span>
          <button type="button" disabled={!report.data} title="On paper, or as a PDF file" onClick={() => printPage()}><Icon name="download" /> Print or save as PDF</button>
        </div>
        <MembershipRequests />
        <MailState late={false} />
        {report.error && <Notice tone="error">{report.error.message}</Notice>}
        {report.data ? <Content report={report.data} /> : !report.error && <Spinner label="Loading" />}
        <MailState late />
      </main>
      <UndoBar />
    </div>
  )
}

function Content({ report }: { report: Report }) {
  const [managed, setManaged] = useState<string | null>(null)
  const spaces = inUse(report)
  const points = calendar(report)
  const manage = (w: WorkspaceRow) => setManaged(w.id)
  const space = spaces.find((w) => w.id === managed)
  const found = hints(report)
  const known = report.since && `Counted since ${formatDay(report.since)}.`
  return (
    <>
      <Tiles report={report} />
      {found.length > 0 && (
        <section className="card hints">
          <h3>To look at</h3>
          <ul>
            {found.map((x) => (
              <li key={x.text} className={x.tone}>
                <Icon name="warning" /><span>{x.text}</span>
                {x.workspace && <button type="button" onClick={() => manage(x.workspace!)}>Manage</button>}
              </li>
            ))}
          </ul>
        </section>
      )}
      <div className="cards">
        <section className="card">
          <h3>Stored in all workspaces</h3>
          <p className="muted small">Recordings with their converted data, at the end of each day. {known}</p>
          <DayChart points={points} kind="line" label="Stored bytes per day" value={(p) => p.row?.size_bytes ?? null}
            about={(p) => (p.row?.recordings == null ? 'The server has no number for this day' : `in ${formatCount(p.row.recordings)} recordings`)} />
        </section>
        <section className="card">
          <h3>Uploads per day</h3>
          <p className="muted small">Recordings that were read, also those that were deleted later. {known}</p>
          <DayChart points={points} kind="columns" label="Uploaded recordings per day" value={(p) => p.row?.uploads ?? (report.since && p.day >= report.since ? 0 : null)}
            about={(p) => (report.since && p.day < report.since ? 'Counting began later' : 'uploaded')} />
        </section>
        <section className="card">
          <h3>Largest workspaces</h3>
          <SizeBars {...largest(spaces)} open={manage} />
        </section>
        <section className="card">
          <h3>Most uploads, last {report.days} days</h3>
          <UploadBars rows={mostUploads(spaces)} open={manage} />
        </section>
      </div>
      <details className="day-table">
        <summary>Show the days as a table</summary>
        <table className="report-table">
          <thead><tr><th>Day</th><th className="right">Uploads</th><th className="right">Recordings</th><th className="right">Stored</th></tr></thead>
          <tbody>
            {[...report.history].reverse().map((x) => <tr key={x.day}><td>{formatDay(x.day)}</td><td className="right">{formatCount(x.uploads)}</td><td className="right">{x.recordings === null ? '–' : formatCount(x.recordings)}</td><td className="right">{x.size_bytes === null ? '–' : formatBytes(x.size_bytes)}</td></tr>)}
          </tbody>
        </table>
      </details>
      {report.ai && <AiUsage ai={report.ai} report={report} />}
      <Spaces report={report} manage={manage} />
      <People report={report} />
      {space && <SpaceDialog space={space} open onClose={() => setManaged(null)} people={report.people} />}
    </>
  )
}

const Tile = ({ label, value, about, children }: { label: string; value: string; about: string; children?: ReactNode }) => (
  <div className="card tile"><span>{label}</span><b>{value}</b>{children}<span className="muted small">{about}</span></div>
)

function Tiles({ report }: { report: Report }) {
  const spaces = inUse(report)
  const sum = (key: 'recordings' | 'size_bytes') => spaces.reduce((n, w) => n + w[key], 0)
  const used = diskPercent(report)
  const tone = used > report.disk_block_percent ? 'critical' : used > report.disk_warn_percent ? 'warning' : ''
  const plural = (role: UserRole) => {
    const n = report.people.filter((p) => p.role === role).length
    return `${formatCount(n)} ${role}${n === 1 ? '' : 's'}`
  }
  const recent = report.people.filter((p) => Date.now() - Date.parse(p.last_login_at) < report.days * 86_400_000).length
  return (
    <div className="tiles">
      <Tile label="Disk of the server" value={`${Math.round(used)}% used`} about={`${formatBytes(report.disk_free)} free of ${formatBytes(report.disk_total)}`}>
        <span className={`meter ${tone}`}><i style={{ width: `${used}%` }} /></span>
      </Tile>
      <Tile label="Recordings" value={formatCount(sum('recordings'))} about={formatBytes(sum('size_bytes')) + (report.trash_bytes ? `, and ${formatBytes(report.trash_bytes)} deleted that can be restored` : '')} />
      <Tile label="Workspaces" value={formatCount(spaces.length)} about={`${formatCount(spaces.filter((w) => w.members).length)} shared`} />
      <Tile label="People" value={formatCount(report.people.length)} about={`${plural('visitor')}, ${plural('member')}. ${formatCount(recent)} signed in within ${report.days} days`} />
    </div>
  )
}

function AiUsage({ ai, report }: { ai: AiReport; report: Report }) {
  const all = totalOf(ai.history)
  const good = suggestionRows(ai)
  const known = !all.questions || tokensOf(all) > 0
  const what = known ? 'Tokens' : 'Questions'
  return (
    <section>
      <div className="files-head">
        <h3>AI usage</h3>
        <span className="muted">{formatCount(all.questions)} questions, {formatCount(all.prompt_tokens)} tokens sent and {formatCount(all.answer_tokens)} received{all.failed > 0 && `. ${formatCount(all.failed)} without a useful answer`}</span>
        <span className="spacer" />
        <button type="button" onClick={() => save('ai_usage', aiTable(ai))}><Icon name="download" /> Save as CSV</button>
      </div>
      {all.uncounted > 0 && <p className="muted small">The AI endpoint has not said the tokens of {formatCount(all.uncounted)} questions, so {known ? 'more were used than these numbers say' : 'only the questions are shown'}.</p>}
      <div className="cards">
        <section className="card">
          <h3>{what} per day</h3>
          <p className="muted small">Of the questions and the answers.{ai.since && ` Counted since ${formatDay(ai.since)}.`}</p>
          <DayChart points={calendar({ days: report.days, ...ai })} kind="columns" label={`${what} of the AI per day`} value={(p) => (p.row ? (known ? tokensOf(p.row) : p.row.questions) : 0)}
            about={(p) => (known ? `tokens in ${formatCount(p.row?.questions ?? 0)} questions` : 'questions')} />
        </section>
        <section className="card">
          <h3>Most {what.toLowerCase()}, last {report.days} days</h3>
          <AiBars rows={mostAi(ai, report.people)} />
        </section>
      </div>
      {ai.uses.length > 0 && (
        <table className="report-table ai-uses">
          <thead><tr><th>Used for</th><th>Model</th><th className="right">Questions</th><th className="right">Without a useful answer</th><th className="right">Tokens sent</th><th className="right">Tokens received</th><th className="right">Average time</th></tr></thead>
          <tbody>
            {ai.uses.map((x) => (
              <tr key={`${x.kind} ${x.model}`}>
                <td>{USES[x.kind]}</td><td>{x.model}</td><td className="right">{formatCount(x.questions)}</td><td className="right">{formatCount(x.failed)}</td>
                <td className="right">{formatCount(x.prompt_tokens)}</td><td className="right">{formatCount(x.answer_tokens)}</td><td className="right">{(x.seconds / x.questions).toFixed(1)} s</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {good.length > 0 && (
        <table className="report-table ai-uses">
          <thead><tr><th title="Each signal and input counts once for each person">Suggestions in the vehicle view by</th><th className="right">Kept</th><th className="right">Changed or removed</th><th className="right">Right</th></tr></thead>
          <tbody>{good.map((x) => <tr key={x.from}><td>{x.from}</td><td className="right">{formatCount(x.kept)}</td><td className="right">{formatCount(x.changed)}</td><td className="right">{x.share}</td></tr>)}</tbody>
        </table>
      )}
    </section>
  )
}

function Spaces({ report, manage }: { report: Report; manage: (w: WorkspaceRow) => void }) {
  const client = useQueryClient()
  const [search, setSearch] = useState('')
  const [all, setAll] = useState(false)
  const [sorting, setSorting] = useState<{ by: SortBy; down: boolean }>({ by: 'size_bytes', down: true })
  const act = useMutation({ mutationFn: (f: () => Promise<unknown>) => f(), onSettled: refreshFiles })
  // The lists only have the workspaces of others on request, so they are read again first.
  const open = (w: WorkspaceRow) => act.mutate(async () => {
    choose(w.id)
    await Promise.all(['workspaces', 'measurements'].map((key) => client.invalidateQueries({ queryKey: [key], refetchType: 'all' })))
    location.hash = placeAddress(w.id)
  })
  const empty = report.workspaces.filter(isEmptyFirst).length
  const restore = (w: WorkspaceRow) => act.mutate(() => api.restoreWorkspace(w.id), { onSuccess: () => useUndo.setState({ undo: null }) })
  const rows = sortSpaces(report.workspaces.filter((w) => (all || search.trim() || !isEmptyFirst(w)) && `${w.name} ${w.owner} ${w.owner_username}`.toLowerCase().includes(search.trim().toLowerCase())), sorting.by, sorting.down)
  const head = (by: SortBy, label: string, right = true) => {
    const on = sorting.by === by
    return (
      <th className={right ? 'right' : ''} aria-sort={on ? (sorting.down ? 'descending' : 'ascending') : undefined}>
        <button type="button" className="sort" onClick={() => setSorting({ by, down: on ? !sorting.down : by !== 'name' && by !== 'owner' })}>{label}{on && <Icon name={sorting.down ? 'down' : 'up'} size={12} />}</button>
      </th>
    )
  }
  return (
    <section>
      <div className="files-head">
        <h3>Workspaces</h3>
        <label className="search"><Icon name="search" /><input type="search" aria-label="Search workspaces" placeholder="Search workspaces" value={search} onChange={(e) => setSearch(e.target.value)} /></label>
        {empty > 0 && <label className="check"><input type="checkbox" checked={all} onChange={(e) => setAll(e.target.checked)} /> Also first workspaces that are empty ({empty})</label>}
        <span className="spacer" />
        <button type="button" onClick={() => save('workspaces', spacesTable(report))}><Icon name="download" /> Save as CSV</button>
      </div>
      {act.error && <Notice tone="error">{act.error.message}</Notice>}
      <table className="report-table">
        <thead><tr>{head('name', 'Workspace', false)}{head('owner', 'Owner', false)}{head('members', 'People')}{head('recordings', 'Recordings')}{head('size_bytes', 'Size')}{head('uploads', `Uploads, ${report.days} days`)}{head('last_used_at', 'Last used')}<th><span className="sr-only">Actions</span></th></tr></thead>
        <tbody>
          {rows.map((w) => (
            <tr key={w.id} className={w.trashed_at ? 'gone' : ''}>
              <td><b>{w.name}</b>{w.gone_at && <div className="small">Deleted, can be restored until {date(w.gone_at)}</div>}</td>
              <td title={w.owner_username}>{w.owner}</td>
              <td className="right">{w.members + 1}</td>
              <td className="right">{formatCount(w.recordings)}</td>
              <td className="right">{formatBytes(w.size_bytes)}</td>
              <td className="right">{formatCount(w.uploads)}</td>
              <td className="right">{date(w.last_used_at)}</td>
              <td className="actions">
                {w.trashed_at ? <button type="button" disabled={act.isPending} onClick={() => restore(w)}>Restore</button> : (
                  <><button type="button" disabled={act.isPending} aria-label={`Open ${w.name} of ${w.owner}`} onClick={() => open(w)}>Open</button><button type="button" aria-label={`Manage ${w.name} of ${w.owner}`} onClick={() => manage(w)}>Manage</button></>
                )}
              </td>
            </tr>
          ))}
          {!rows.length && <tr><td colSpan={8} className="empty">{search ? `No workspace matches “${search}”.` : 'No workspace is in use yet.'}</td></tr>}
        </tbody>
      </table>
    </section>
  )
}

function People({ report }: { report: Report }) {
  const client = useQueryClient()
  const me = useMe().data?.user
  const [search, setSearch] = useState('')
  const [dialog, setDialog] = useState<'roles' | 'changes' | null>(null)
  const limits = useMembership().data
  const give = useMutation({
    mutationFn: ({ person, role }: { person: PersonRow; role: PersonRow['role'] }) => api.giveRole(person.id, role),
    onSuccess: async (_, { person }) => {
      if (person.id === me?.id) { await client.invalidateQueries({ queryKey: ['me'] }); location.hash = '#/' }
    },
    onSettled: () => Promise.all(['report', 'membership-requests', 'role-changes'].map((key) => client.invalidateQueries({ queryKey: [key] }))),
  })
  function set(person: PersonRow, role: UserRole) {
    const limit = limits && formatBytes(limits[LIMIT[role]])
    const less = `${role === 'visitor' ? 'a visitor, with one workspace, and without sharing, pins and the AI' : 'a member'}${limit ? `. The limit is ${limit}` : ''}. Nothing is deleted, also not what is above the limit.`
    const question = role === 'admin'
      ? `Make ${person.name} an administrator? Administrators can open, change and delete everything in all workspaces, and give roles to others.`
      : person.id === me?.id ? 'Give up your own role as an administrator? Only another administrator can give it back.'
        : person.role === 'admin' ? `${person.name} will lose access to the workspaces of others, and be ${less}`
          : role === 'visitor' ? `${person.name} will be ${less}` : null
    if (!question || confirm(question)) give.mutate({ person, role })
  }
  const rows = report.people.filter((p) => `${p.name} ${p.username} ${ROLES[p.role]}`.toLowerCase().includes(search.trim().toLowerCase()))
  return (
    <section>
      <div className="files-head">
        <h3>People and roles</h3>
        <label className="search"><Icon name="search" /><input type="search" aria-label="Search people" placeholder="Search a name or role" value={search} onChange={(e) => setSearch(e.target.value)} /></label>
        <button type="button" onClick={() => setDialog('roles')}>What the roles can do</button>
        <button type="button" onClick={() => setDialog('changes')}>Changes of roles</button>
        <span className="spacer" />
        <button type="button" onClick={() => save('people', peopleTable(report))}><Icon name="download" /> Save as CSV</button>
      </div>
      {give.error && <Notice tone="error">{give.error.message}</Notice>}
      <table className="report-table">
        <thead><tr><th>Name</th><th>Role</th><th className="right">Own workspaces</th><th>Stored</th><th className="right">Last sign-in</th></tr></thead>
        <tbody>
          {rows.map((p) => {
            const part = p.used_bytes / p.quota_bytes
            return (
              <tr key={p.id}>
                <td><b>{p.name}</b>{p.id === me?.id && ' (you)'}{!p.active && ' (disabled)'}<div className="muted small">{p.username}</div></td>
                <td>
                  <select aria-label={`Role of ${p.name}`} value={p.role} disabled={p.fixed || give.isPending} onChange={(e) => set(p, e.target.value as UserRole)}>
                    {(['visitor', 'member', 'admin'] as const).map((x) => <option key={x} value={x}>{ROLES[x]}</option>)}
                  </select>
                  {p.fixed && <div className="muted small">By the settings of the server</div>}
                </td>
                <td className="right">{p.workspaces}</td>
                <td><span className={`meter ${part >= 1 ? 'critical' : part >= 0.8 ? 'warning' : ''}`}><i style={{ width: `${Math.min(100, part * 100)}%` }} /></span> {formatBytes(p.used_bytes)} <span className="muted">of {formatBytes(p.quota_bytes)}</span></td>
                <td className="right">{date(p.last_login_at)}</td>
              </tr>
            )
          })}
          {!rows.length && <tr><td colSpan={5} className="empty">Nobody matches “{search}”.</td></tr>}
        </tbody>
      </table>
      <p className="muted hint">People are in this list after they have signed in for the first time. Then they are visitors.</p>
      <RolesDialog open={dialog === 'roles'} onClose={() => setDialog(null)} />
      <ChangesDialog open={dialog === 'changes'} onClose={() => setDialog(null)} />
    </section>
  )
}
