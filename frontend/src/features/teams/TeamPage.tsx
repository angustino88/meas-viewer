import { useMutation } from '@tanstack/react-query'
import { type FormEvent, useState } from 'react'
import { api } from '../../api/client'
import type { Team, TeamPerson, TeamRole } from '../../api/types'
import { formatBytes, formatCount } from '../../shared/format'
import { useTitle } from '../../shared/title'
import { Dialog, Icon, IconButton, Notice, Spinner, ThemeButton, Tile } from '../../shared/ui'
import { UserMenu } from '../account/UserMenu'
import { FeedbackButton } from '../feedback/FeedbackButton'
import { useMe } from '../login/Login'
import { Brand } from '../spaces/Brand'
import { Asking } from './Asking'
import { FindPerson } from './FindPerson'
import { ProxyDialog } from './ProxyDialog'
import { openTeamWindow, useRefreshTeams, useTeam } from './state'
import { date, list, period, space, TEAM_ROLES } from './teams'
import { TeamFields } from './TeamWindow'

/** A team: who is in it, who wants to join, and what belongs to it. Managers can change it. */
export function TeamPage({ id }: { id: string }) {
  const team = useTeam(id)
  const [settings, setSettings] = useState(false)
  useTitle(team.data?.name ?? 'Team')
  return (
    <div className="files admin">
      <header className="appbar">
        <Brand />
        <span className="spacer" />
        <FeedbackButton />
        <ThemeButton />
        <UserMenu />
      </header>
      <main>
        <div className="files-head">
          <button type="button" onClick={() => { location.hash = '#/' }}><Icon name="back" /> All files</button>
          <h2>{team.data?.name ?? 'Team'}</h2>
          {team.data && <span className="muted">{[team.data.cost_center && `Cost center ${team.data.cost_center}`, team.data.about].filter(Boolean).join(' · ')}</span>}
          <span className="spacer" />
          {team.data?.manages && <button type="button" onClick={() => setSettings(true)}><Icon name="edit" /> Settings</button>}
        </div>
        {team.error && <Notice tone="error">{team.error.message}</Notice>}
        {team.data ? <Content key={id} team={team.data} /> : !team.error && <Spinner label="Loading" />}
        {team.data && <Settings team={team.data} open={settings} onClose={() => setSettings(false)} />}
      </main>
    </div>
  )
}

function Content({ team }: { team: Team }) {
  const me = useMe().data?.user
  const own = team.people.find((x) => x.user_id === me?.id)
  const managers = team.people.filter((x) => x.role === 'manager')
  const members = team.people.length - managers.length
  const part = team.quota_bytes ? team.used_bytes / team.quota_bytes : 1
  return (
    <>
      {!own && <p className="muted">You are viewing this team as an administrator. You are not a member.</p>}
      {team.answers && (
        <Asking title="Pending requests" rows={team.waiting} yes="Approve" answer={(id, approve, text) => api.answerRequest(team.id, id, approve, text)}
          about={team.proxy_for.length > 0 ? <span className="muted small">You are the proxy for {list(team.proxy_for)}</span> : <span className="muted small">{proxiesText(managers)}</span>} />
      )}
      <div className="tiles of-team">
        <Tile label="Storage" value={formatBytes(team.used_bytes)} about={`of ${space(team.quota_bytes)}, in ${formatCount(team.recordings)} recording${team.recordings === 1 ? '' : 's'}`}>
          <span className={`meter ${part >= 1 ? 'critical' : part >= 0.8 ? 'warning' : ''}`}><i style={{ width: `${Math.min(100, part * 100)}%` }} /></span>
        </Tile>
        <Tile label="People" value={formatCount(team.people.length)} about={`${managers.length} manager${managers.length === 1 ? '' : 's'}, ${members} member${members === 1 ? '' : 's'}`} />
        <Tile label="Workspaces" value={formatCount(team.workspaces)} about="Remain with the team when members leave" />
      </div>
      <People team={team} own={own} />
      {team.answered.length > 0 && (
        <details className="day-table">
          <summary>Show request history</summary>
          <table className="report-table">
            <thead><tr><th>Name</th><th>Decision</th><th>Decided by</th><th className="right">Date</th></tr></thead>
            <tbody>{team.answered.map((x) => <tr key={x.id}><td><b>{x.name}</b></td><td>{x.state === 'approved' ? 'Approved' : 'Declined'}{x.answer && <span className="muted">: {x.answer}</span>}</td><td>{x.by}{x.for_ && `, for ${x.for_}`}</td><td className="right">{date(x.at)}</td></tr>)}</tbody>
          </table>
        </details>
      )}
    </>
  )
}

const proxiesText = (managers: TeamPerson[]) => managers.flatMap((x) => (x.proxy ? [`${x.proxy.name} is the proxy for ${x.name} ${period(x.proxy)}`] : [])).join('. ')

function People({ team, own }: { team: Team; own: TeamPerson | undefined }) {
  const refresh = useRefreshTeams()
  const act = useMutation({ mutationFn: (f: () => Promise<void>) => f(), onSettled: refresh })
  const [proxyOf, setProxyOf] = useState<string | null>(null)
  const manages = team.manages
  function setRole(x: TeamPerson, role: TeamRole) {
    const question = role === 'manager'
      ? `Make ${x.name} a manager of ${team.name}? Managers can change the team and its members, and have access to all its workspaces.`
      : x === own ? 'Give up your role as manager? Only another manager can restore it.' : null
    if (!question || confirm(question)) act.mutate(() => api.setTeamRole(team.id, x.user_id, role))
  }
  function remove(x: TeamPerson) {
    const question = x === own
      ? `Leave ${team.name}? Your access to its workspaces ends immediately. Your uploads remain with the team, and My workspace is not affected.`
      : `Remove ${x.name} from ${team.name}? Access to its workspaces ends immediately. All recordings remain with the team.`
    if (confirm(question)) act.mutate(() => api.removeFromTeam(team.id, x.user_id), { onSuccess: () => { if (x === own) location.hash = '#/' } })
  }
  const person = team.people.find((x) => x.user_id === proxyOf)
  return (
    <section className="team-people">
      <div className="files-head">
        <h3>People</h3>
        <span className="spacer" />
        {own && <button type="button" onClick={() => openTeamWindow(null, 'join')}>Join another team</button>}
        {own && <button type="button" disabled={act.isPending} onClick={() => remove(own)}>Leave team</button>}
      </div>
      {act.error && <Notice tone="error">{act.error.message}</Notice>}
      {manages && (
        <div className="find-person">
          <FindPerson action="Add to team" busy={act.isPending} without={team.people.map((x) => x.username)} onType={act.reset} pick={(username) => act.mutateAsync(() => api.addToTeam(team.id, username))} />
          <p className="muted small">For people without a team who have signed in to Meadas at least once. Members of other teams must request to join.</p>
        </div>
      )}
      <table className="report-table">
        <thead><tr><th>Name</th><th>Role</th><th>Member since</th>{manages && <><th>Proxy</th><th className="right">Last sign-in</th><th><span className="sr-only">Actions</span></th></>}</tr></thead>
        <tbody>
          {team.people.map((x) => (
            <tr key={x.user_id}>
              <td className="full-name"><b>{x.name}</b>{x === own && ' (you)'}<div className="muted small">{x.username}</div></td>
              <td>{manages ? (
                <select aria-label={`Role of ${x.name}`} value={x.role} disabled={act.isPending} onChange={(e) => setRole(x, e.target.value as TeamRole)}>
                  {(['manager', 'member'] as const).map((role) => <option key={role} value={role}>{TEAM_ROLES[role]}</option>)}
                </select>
              ) : TEAM_ROLES[x.role]}</td>
              <td>{date(x.since)}</td>
              {manages && (
                <>
                  <td>{x.role === 'manager' && <button type="button" aria-label={`Proxy for ${x.name}${x.proxy ? `: ${x.proxy.name}, ${period(x.proxy)}` : ''}`} onClick={() => setProxyOf(x.user_id)}>{x.proxy ? `${x.proxy.name}, ${period(x.proxy)}` : 'Assign proxy'}</button>}</td>
                  <td className="right">{x.last_login_at && date(x.last_login_at)}</td>
                  <td className="actions">{x !== own && <IconButton icon="close" label={`Remove ${x.name} from the team`} disabled={act.isPending} onClick={() => remove(x)} />}</td>
                </>
              )}
            </tr>
          ))}
        </tbody>
      </table>
      <ProxyDialog team={team} manager={person} own={person !== undefined && person === own} onClose={() => setProxyOf(null)} />
    </section>
  )
}

const WHAT = { name: 'Name', cost_center: 'Cost center' } as const

function Settings({ team, open, onClose }: { team: Team; open: boolean; onClose: () => void }) {
  return <Dialog title="Team settings" open={open} onClose={onClose} className="team-dialog"><SettingsForm team={team} done={onClose} /></Dialog>
}

function SettingsForm({ team, done }: { team: Team; done: () => void }) {
  const refresh = useRefreshTeams()
  const [name, setName] = useState(team.name), [center, setCenter] = useState(team.cost_center ?? ''), [about, setAbout] = useState(team.about)
  const save = useMutation({ mutationFn: () => api.changeTeam(team.id, { name, about, cost_center: center }), onSuccess: async () => { await refresh(); done() } })
  const close = useMutation({ mutationFn: () => api.closeTeam(team.id), onSuccess: async () => { done(); location.hash = '#/'; await refresh() } })
  const ready = !!name.trim() && !!center.trim() && (name !== team.name || center !== team.cost_center || about !== team.about)
  const submit = (e: FormEvent) => { e.preventDefault(); if (ready && !save.isPending) save.mutate() }
  const error = save.error ?? close.error
  return (
    <div className="team-window">
      <form onSubmit={submit}>
        <TeamFields {...{ name, setName, center, setCenter, about, setAbout }} />
        {error && <Notice tone="error">{error.message}</Notice>}
        <footer><span className="muted small">Changes take effect immediately. Administrators are notified when the cost center changes.</span><button type="submit" className="primary" disabled={!ready || save.isPending}>Save</button></footer>
      </form>
      {team.changes.length > 0 && (
        <section>
          <h3>Change history</h3>
          <table className="report-table">
            <thead><tr><th>Field</th><th>Previous value</th><th>New value</th><th>Changed by</th><th className="right">Date</th></tr></thead>
            <tbody>{team.changes.map((x) => <tr key={`${x.at} ${x.what}`}><td>{WHAT[x.what]}</td><td>{x.before}</td><td>{x.after}</td><td>{x.by}</td><td className="right">{date(x.at)}</td></tr>)}</tbody>
          </table>
        </section>
      )}
      <section>
        <h3>Close team</h3>
        <footer><span className="muted small">All memberships end. The team must not have any workspaces.</span><button type="button" className="danger" disabled={close.isPending} onClick={() => { if (confirm(`Close ${team.name}? All memberships end, and the team cannot be restored.`)) close.mutate() }}>Close team</button></footer>
      </section>
    </div>
  )
}
