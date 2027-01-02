import { useMutation, useQueryClient } from '@tanstack/react-query'
import { type FormEvent, type ReactNode, useEffect, useState } from 'react'
import { api } from '../../api/client'
import type { MyTeam, TeamRequest } from '../../api/types'
import { Dialog, Icon, IconButton, Notice, Spinner } from '../../shared/ui'
import { useNotifications, useRefreshBell } from '../account/notifications'
import { useMe } from '../login/Login'
import { MOST_SIGNALS, useWorkspace } from '../workspace/store'
import { PriceNote } from './PriceList'
import { closeTeamWindow, openTeamWindow, TEAM, teamAddress, useCard, useMyTeam, useTeams, useTeamWindow, type View } from './state'
import { date, findTeams, gains, list, newAnswer, rights, ROLES, space, type Value, type Why, whyText } from './teams'

/** Stands where people in a team have something that others do not have. */
export function TeamsOnly({ about, children }: { about: Why; children: ReactNode }) {
  const waiting = useMyTeam().data?.request?.state === 'waiting'
  return (
    <div className="teams-only"><Icon name="lock" /><span>{children}</span><button type="button" onClick={() => openTeamWindow(about)}>{waiting ? 'Request pending' : 'Join a team'}</button></div>
  )
}

/** Without a team: how many signals somebody can still add. */
export function SignalsMeter() {
  const most = useWorkspace((s) => s.most)
  const count = useWorkspace((s) => Object.keys(s.signals).length)
  if (most >= MOST_SIGNALS) return null
  const full = count >= most
  return (
    <div className="signals-meter">
      <span><b>{Math.min(count, most)}</b> of {most} signals</span>
      <span className="meter"><i style={{ width: `${Math.min(100, (count / most) * 100)}%` }} /></span>
      <button type="button" className="link" onClick={() => openTeamWindow('signals')}>{full ? 'Increase the limit' : 'About the limit'}</button>
    </div>
  )
}

const shown = (x: Value) => (x === true ? <span role="img" aria-label="Yes" className="good"><Icon name="check" /></span> : x === false ? <span className="muted" aria-label="No">–</span> : x)

/** What people can do in the whole tool. */
export function RoleTable({ limits }: { limits: MyTeam }) {
  return (
    <table>
      <thead><tr><th>Permission</th><th>{ROLES.visitor}</th><th>{ROLES.member}</th></tr></thead>
      <tbody>{rights(limits).map(([what, visitor, member]) => <tr key={what}><td>{what}</td><td>{shown(visitor)}</td><td>{shown(member)}</td></tr>)}</tbody>
    </table>
  )
}

/** The window to join or to create a team. It also notices when the team or the role has changed, because it is on every page. */
export function TeamWindow() {
  const client = useQueryClient()
  const { open, why, view } = useTeamWindow()
  const { data } = useMyTeam()
  const user = useMe().data?.user
  const other = !!data && !!user && (data.role !== user.role || (data.team?.id ?? null) !== (user.team?.id ?? null))
  useEffect(() => {
    if (other) for (const key of ['me', 'ai', 'jira', 'usage', 'workspaces', 'measurements', 'notifications', 'teams']) void client.invalidateQueries({ queryKey: [key] })
  }, [other, client])
  // The link in an e-mail
  const own = data?.team?.id
  useEffect(() => {
    const follow = () => {
      if (location.hash !== TEAM || !data) return
      history.replaceState(null, '', own ? teamAddress(own) : '#/')
      if (own) dispatchEvent(new HashChangeEvent('hashchange')); else openTeamWindow()
    }
    follow()
    addEventListener('hashchange', follow)
    return () => removeEventListener('hashchange', follow)
  }, [own, data])
  // More signals than somebody without a team can see
  useEffect(() => useWorkspace.subscribe((s, old) => { if (s.refused > old.refused) openTeamWindow('signals') }), [])
  const show = (view: View) => useTeamWindow.setState({ view })
  const waiting = data?.request?.state === 'waiting'
  const title = waiting || view === 'start' ? 'Team membership' : view === 'join' ? 'Join a team' : 'Create a team'
  return (
    <Dialog key={view} title={title} className="team-dialog" open={open} onClose={closeTeamWindow}>
      {!data ? <Spinner label="Loading" /> : (
        <div className="team-window">
          {waiting ? <Waiting request={data.request!} /> : view === 'join' ? <Join data={data} back={() => show('start')} /> : view === 'create' ? <Create back={() => show('start')} /> : <Start data={data} why={data.team ? null : why} show={show} />}
        </div>
      )}
    </Dialog>
  )
}

/** Sends something about the own request. */
function useAsk() {
  const client = useQueryClient()
  const refresh = useRefreshBell()
  return useMutation({
    mutationFn: (f: () => Promise<MyTeam>) => f(),
    onSuccess: (now) => { client.setQueryData(['my-team'], now); void refresh() },
    onError: () => client.invalidateQueries({ queryKey: ['my-team'] }), // it was answered meanwhile
  })
}

function Start({ data, why, show }: { data: MyTeam; why: Why | null; show: (view: View) => void }) {
  const { team, request } = data
  return (
    <>
      {why && <p className="why"><Icon name="lock" />{whyText(why, data)}</p>}
      {!team && request?.state === 'declined' && <Notice tone="warning">Your request to {request.new ? 'create' : 'join'} {request.team} was declined by {request.decided_by} on {date(request.decided_at!)}.{request.answer && ` Reason: ${request.answer}`}</Notice>}
      <div className="plans">
        <Plan of="visitor" title="Without a team" now={!team} data={data} />
        <Plan of="member" title="With a team" now={!!team} data={data}>
          <button type="button" className="primary" onClick={() => show('join')}>{team ? 'Join another team' : 'Join a team'}</button>
          {!team && <button type="button" onClick={() => show('create')}>Create a team</button>}
        </Plan>
      </div>
      {!team && <PriceNote />}
      <p className="muted small">You can be a member of one team at a time. If you leave a team, My workspace is not affected, and all other workspaces remain with the team.</p>
    </>
  )
}

function Plan({ of, title, now, data, children }: { of: 'visitor' | 'member'; title: string; now: boolean; data: MyTeam; children?: ReactNode }) {
  const signals = of === 'visitor' ? data.visitor_signals : MOST_SIGNALS
  return (
    <section className={`plan ${of}`} aria-label={title}>
      <header><h3>{title}</h3>{now && <span className="tag">Current</span>}</header>
      <p className="figures">
        <span><b>{space(of === 'visitor' ? data.person_bytes : data.team_bytes)}</b> {of === 'visitor' ? 'personal storage' : 'team storage'}</span>
        <span><b>{signals}</b> signals per graph</span>
      </p>
      <ul>
        {rights(data).slice(2).map(([what, visitor, member]) => {
          const value = of === 'visitor' ? visitor : member
          return <li key={what} className={value ? '' : 'without'}><Icon name={value ? 'check' : 'close'} size={15} /><span><span className="sr-only">{value ? 'Yes: ' : 'No: '}</span>{what}</span></li>
        })}
      </ul>
      {children && <footer>{children}</footer>}
    </section>
  )
}

const Back = ({ back }: { back: () => void }) => <button type="button" onClick={back}><Icon name="back" /> Back</button>

function Join({ data, back }: { data: MyTeam; back: () => void }) {
  const teams = useTeams()
  const ask = useAsk()
  const [search, setSearch] = useState('')
  const [chosen, setChosen] = useState<string | null>(null)
  const [reason, setReason] = useState('')
  const others = teams.data?.filter((x) => x.id !== data.team?.id) ?? []
  const found = findTeams(others, search.trim())
  const team = found.find((x) => x.id === chosen)
  const send = (e: FormEvent) => { e.preventDefault(); if (team && reason.trim() && !ask.isPending) ask.mutate(() => api.askToJoin(team.id, reason)) }
  return (
    <form onSubmit={send}>
      <p>{data.team ? `You can be a member of one team at a time. Once your request is approved, your membership in ${data.team.name} ends automatically.` : 'You can be a member of one team at a time. My workspace remains private.'}</p>
      {others.length > 5 && <label className="search"><Icon name="search" /><input type="search" aria-label="Search teams" placeholder="Search by team or manager" value={search} onChange={(e) => setSearch(e.target.value)} /></label>}
      {teams.error && <Notice tone="error">{teams.error.message}</Notice>}
      {teams.isPending ? <Spinner label="Loading" /> : found.length ? (
        <ul className="team-list" role="radiogroup" aria-label="Teams">
          {found.map((x) => (
            <li key={x.id}>
              <label>
                <input type="radio" name="team" checked={x.id === chosen} onChange={() => setChosen(x.id)} />
                <span><b>{x.name}</b>{x.about && <span className="muted small">{x.about}</span>}</span>
                <span className="muted small right">{list(x.managers)}<br />{x.people} {x.people === 1 ? 'person' : 'people'}</span>
              </label>
            </li>
          ))}
        </ul>
      ) : <p className="muted">{search ? `No results for “${search}”.` : 'No other teams are available. Go back to create one.'}</p>}
      <label>Reason for joining<textarea required rows={2} maxLength={1000} placeholder="For example, your project or area of testing" value={reason} onChange={(e) => setReason(e.target.value)} /></label>
      {ask.error && <Notice tone="error">{ask.error.message}</Notice>}
      <footer><Back back={back} /><span className="muted small">{team ? `The managers of ${team.name} will review your request.` : 'Select a team.'}</span><button type="submit" className="primary" disabled={!team || !reason.trim() || ask.isPending}>Send request</button></footer>
    </form>
  )
}

function Create({ back }: { back: () => void }) {
  const admin = useMe().data?.user.role === 'admin'
  const ask = useAsk()
  const [name, setName] = useState(''), [center, setCenter] = useState(''), [about, setAbout] = useState('')
  const ready = !!name.trim() && !!center.trim()
  const send = (e: FormEvent) => {
    e.preventDefault()
    if (ready && !ask.isPending) ask.mutate(() => api.askForTeam({ name, about, cost_center: center }), { onSuccess: (now) => { if (now.team) { closeTeamWindow(); location.hash = teamAddress(now.team.id) } } })
  }
  return (
    <form onSubmit={send}>
      <TeamFields {...{ name, setName, center, setCenter, about, setAbout }} />
      <PriceNote />
      {ask.error && <Notice tone="error">{ask.error.message}</Notice>}
      <footer><Back back={back} /><span className="muted small">{admin ? 'As an administrator, you do not need approval.' : 'An administrator must approve the team. You can change these details later.'}</span><button type="submit" className="primary" disabled={!ready || ask.isPending}>Create team</button></footer>
    </form>
  )
}

interface Fields { name: string; setName: (to: string) => void; center: string; setCenter: (to: string) => void; about: string; setAbout: (to: string) => void }
export const TeamFields = ({ name, setName, center, setCenter, about, setAbout }: Fields) => (
  <>
    <div className="pair">
      <label>Name<input required maxLength={80} value={name} onChange={(e) => setName(e.target.value)} /></label>
      <label>Cost center<input required maxLength={40} value={center} onChange={(e) => setCenter(e.target.value)} /></label>
    </div>
    <label>Description<input maxLength={200} placeholder="Helps others find the right team" value={about} onChange={(e) => setAbout(e.target.value)} /></label>
  </>
)

/** Where a request stands. */
function Waiting({ request }: { request: TeamRequest }) {
  const ask = useAsk()
  const mail = useNotifications().data?.mail
  const byMail = mail?.address && mail.topics.teams
  const reviewers = request.new ? 'the administrators' : 'the managers of the team'
  return (
    <div className="request-state" role="status">
      <p>{request.new ? 'New team' : 'Request to join'}: <b>{request.team}</b>{request.new && `, cost center ${request.cost_center}`}</p>
      <ol>
        <li className="done"><Icon name="check" size={14} /><b>Submitted</b><span>{date(request.created_at)}</span></li>
        <li className="now" aria-current="step"><i /><b>Under review</b><span>By {reviewers}</span></li>
        <li><i /><b>Decision</b><span>{byMail ? `You will be notified here and at ${mail.address}` : 'You will be notified here'}</span></li>
      </ol>
      {request.reason && <blockquote>{request.reason}</blockquote>}
      {ask.error && <Notice tone="error">{ask.error.message}</Notice>}
      <footer><button type="button" disabled={ask.isPending} onClick={() => ask.mutate(api.withdrawRequest)}>Withdraw request</button></footer>
    </div>
  )
}

/** On the page with all files: the answer until it is closed, else what people get in a team. */
export function TeamNotice() {
  const { data } = useMyTeam()
  if (!data) return null
  const answer = newAnswer(data)
  return answer ? <Answer data={data} answer={answer} /> : data.team || data.role === 'admin' ? null : <NoTeamCard data={data} />
}

function Answer({ data, answer }: { data: MyTeam; answer: 'approved' | 'declined' }) {
  const client = useQueryClient()
  const refresh = useRefreshBell()
  const close = useMutation({ mutationFn: api.seenAnswer, onSettled: () => Promise.all([client.invalidateQueries({ queryKey: ['my-team'] }), refresh()]) })
  const request = data.request!
  const yes = answer === 'approved'
  return (
    <section className="visitor-card" role="status">
      <span className="badge"><Icon name={yes ? 'star' : 'warning'} size={20} /></span>
      <div>
        <b>{yes ? `Your request to ${request.new ? 'create' : 'join'} ${request.team} was approved` : `Your request to ${request.new ? 'create' : 'join'} ${request.team} was declined`}</b>
        {request.answer && <span>Comment from {request.decided_by}: {request.answer}</span>}
        {yes && <span>{data.team!.role === 'manager' ? 'You are the manager of this team. Add members and create the first workspace.' : 'You now have access to the workspaces of the team, and can create and share new ones.'}</span>}
      </div>
      {yes ? <a className="button" href={teamAddress(data.team!.id)}>Open team</a> : <button type="button" onClick={() => openTeamWindow()}>New request</button>}
      <button type="button" disabled={close.isPending} onClick={() => close.mutate()}>Dismiss</button>
    </section>
  )
}

/** Goes away for a month when it is closed. The menu of the account still has it. */
function NoTeamCard({ data }: { data: MyTeam }) {
  const { hidden, hide } = useCard()
  if (hidden || data.request?.state === 'waiting') return null
  return (
    <section className="visitor-card">
      <span className="badge"><Icon name="star" size={20} /></span>
      <div>
        <b>You are not a member of a team</b>
        <span>Benefits of a team: {gains(data).join(' · ')}</span>
      </div>
      <button type="button" className="primary" onClick={() => openTeamWindow()}>Join a team</button>
      <IconButton icon="close" label="Hide for one month" onClick={hide} />
    </section>
  )
}
