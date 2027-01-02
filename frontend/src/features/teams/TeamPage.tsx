import { useMutation } from '@tanstack/react-query'
import { useState } from 'react'
import { api } from '../../api/client'
import type { Team, TeamPerson, TeamRole } from '../../api/types'
import { formatBytes, formatCount } from '../../shared/format'
import { formatMoney, monthName } from '../../shared/money'
import { useTitle } from '../../shared/title'
import { Icon, IconButton, Meter, Notice, Spinner, ThemeButton, Tile } from '../../shared/ui'
import { UserMenu } from '../account/UserMenu'
import { FeedbackButton } from '../feedback/FeedbackButton'
import { useMe } from '../login/Login'
import { Brand } from '../spaces/Brand'
import { Asking } from './Asking'
import { Bills } from './Bills'
import { AiCost, MonthCosts } from './Costs'
import { FindPerson } from './FindPerson'
import { ProxyDialog } from './ProxyDialog'
import { PriceNote } from './PriceList'
import { ServiceRow } from './Services'
import { TeamSettings } from './Settings'
import { openTeamWindow, useRefreshTeams, useTeam } from './state'
import { date, decisions, list, period, space, TEAM_ROLES } from './teams'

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
        {team.data && <TeamSettings team={team.data} open={settings} onClose={() => setSettings(false)} />}
      </main>
    </div>
  )
}

function Content({ team }: { team: Team }) {
  const me = useMe().data?.user
  const own = team.people.find((x) => x.user_id === me?.id)
  const managers = team.people.filter((x) => x.role === 'manager')
  const members = team.people.length - managers.length
  const { costs, currency } = team
  const decides = own?.role === 'manager' || team.proxy_for.length > 0
  const waiting = team.services.filter((x) => x.state === 'waiting')
  const history = decisions(team)
  const part = team.quota_bytes ? team.used_bytes / team.quota_bytes : 1
  return (
    <>
      {!own && <p className="muted">You are viewing this team as an administrator. You are not a member.</p>}
      {team.answers && (
        <Asking title="Pending requests" rows={team.waiting} currency={currency} yes="Approve" more={waiting.map((x) => <ServiceRow key={x.id} x={x} team={team} decides={decides} />)} answer={(id, approve, text) => api.answerRequest(team.id, id, approve, text)}
          about={team.proxy_for.length > 0 ? <span className="muted small">You are the proxy for {list(team.proxy_for)}</span> : <span className="muted small">{proxiesText(managers)}</span>} />
      )}
      <div className={`tiles ${costs ? '' : 'of-team'}`}>
        {costs && (
          <Tile label="Cost this month" value={formatMoney(costs.total, currency)} about={`${team.most === null ? 'No limit' : `of ${formatMoney(team.most, currency)}`}. Forecast for ${monthName(costs.month, false)}: ${formatMoney(costs.forecast, currency)}`}>
            {team.most !== null && <Meter part={team.most ? costs.total / team.most : 1} warn={0.8} />}
          </Tile>
        )}
        <Tile label="Storage" value={formatBytes(team.used_bytes)} about={`of ${space(team.quota_bytes)}, in ${formatCount(team.recordings)} recording${team.recordings === 1 ? '' : 's'}`}>
          <Meter part={part} warn={0.8} />
        </Tile>
        <Tile label="People" value={formatCount(team.people.length)} about={`${managers.length} manager${managers.length === 1 ? '' : 's'}, ${members} member${members === 1 ? '' : 's'}`} />
        <Tile label="Workspaces" value={formatCount(team.workspaces)} about="Remain with the team when members leave" />
      </div>
      {costs ? <MonthCosts team={team} costs={costs} /> : <PriceNote />}
      {team.bills.length > 0 && <Bills team={team} />}
      <People team={team} own={own} />
      {history.length > 0 && (
        <details className="day-table">
          <summary>Show request history</summary>
          <table className="report-table">
            <thead><tr><th>Request</th><th>Decision</th><th>Decided by</th><th className="right">Date</th></tr></thead>
            <tbody>{history.map((x) => <tr key={x.id}><td><b>{x.title}</b><div className="muted small">{x.about}</div></td><td>{x.state === 'approved' ? 'Approved' : 'Declined'}{x.answer && <span className="muted">: {x.answer}</span>}</td><td>{x.by}</td><td className="right">{date(x.at)}</td></tr>)}</tbody>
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
        <thead><tr><th>Name</th><th>Role</th><th>Member since</th>{team.costs?.people && <th>AI this month</th>}{manages && <><th>Proxy</th><th className="right">Last sign-in</th><th><span className="sr-only">Actions</span></th></>}</tr></thead>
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
              {team.costs?.people && <td><AiCost of={team.costs.people[x.user_id]} currency={team.currency} /></td>}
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
