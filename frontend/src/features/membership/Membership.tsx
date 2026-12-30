import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { type FormEvent, type ReactNode, useEffect, useState } from 'react'
import { api } from '../../api/client'
import type { Membership, UserRole } from '../../api/types'
import { Dialog, Icon, IconButton, Notice, Spinner } from '../../shared/ui'
import { useNotifications, useRefreshBell } from '../account/notifications'
import { useMe } from '../login/Login'
import { MOST_SIGNALS, useWorkspace } from '../workspace/store'
import { gains, LIMIT, newAnswer, rights, ROLES, signalsOf, space, type Value, type Why, whyText } from './membership'
import { closeMembership, MEMBERSHIP, openMembership, useCard, useMembership, useMembershipDialog } from './state'

const date = (text: string) => new Date(text).toLocaleDateString('en-GB', { dateStyle: 'medium' })

/** Stands where members have something that visitors do not have. */
export function MembersOnly({ about, children }: { about: Why; children: ReactNode }) {
  const waiting = useMembership().data?.request?.state === 'waiting'
  return (
    <div className="members-only"><Icon name="lock" /><span>{children}</span><button type="button" onClick={() => openMembership(about)}>{waiting ? 'Membership requested' : 'Become a member'}</button></div>
  )
}

/** For visitors: how many signals they can still add. */
export function SignalsMeter() {
  const most = useWorkspace((s) => s.most)
  const count = useWorkspace((s) => Object.keys(s.signals).length)
  if (most >= MOST_SIGNALS) return null
  const full = count >= most
  return (
    <div className="signals-meter">
      <span><b>{Math.min(count, most)}</b> of {most} signals</span>
      <span className="meter"><i style={{ width: `${Math.min(100, (count / most) * 100)}%` }} /></span>
      <button type="button" className="link" onClick={() => openMembership('signals')}>{full ? 'Show more at once' : 'About the limit'}</button>
    </div>
  )
}

const shown = (x: Value) => (x === true ? <span role="img" aria-label="Yes" className="good"><Icon name="check" /></span> : x === false ? <span className="muted" aria-label="No">–</span> : x)

/** What each role can do in the whole tool. */
export function RoleTable({ limits, roles }: { limits: Membership; roles: UserRole[] }) {
  return (
    <table>
      <thead><tr><th>In the whole tool</th>{roles.map((x) => <th key={x}>{ROLES[x]}</th>)}</tr></thead>
      <tbody>
        <tr><td>Storage for all own workspaces together</td>{roles.map((x) => <td key={x}>{space(limits[LIMIT[x]])}</td>)}</tr>
        {rights(limits).map(([what, visitor, member]) => <tr key={what}><td>{what}</td>{roles.map((x) => <td key={x}>{shown(x === 'visitor' ? visitor : member)}</td>)}</tr>)}
      </tbody>
    </table>
  )
}

/** The window about the membership. It also notices when the role has changed, because it is on every page. */
export function MembershipDialog() {
  const client = useQueryClient()
  const { open, why } = useMembershipDialog()
  const { data } = useMembership()
  const role = useMe().data?.user.role
  const other = !!data && !!role && data.role !== role
  useEffect(() => {
    if (other) for (const key of ['me', 'ai', 'jira', 'usage', 'workspaces', 'measurements', 'notifications']) void client.invalidateQueries({ queryKey: [key] })
  }, [other, client])
  // The link in an e-mail
  useEffect(() => {
    const follow = () => { if (location.hash === MEMBERSHIP) { history.replaceState(null, '', '#/'); openMembership() } }
    follow()
    addEventListener('hashchange', follow)
    return () => removeEventListener('hashchange', follow)
  }, [])
  // More signals than a visitor can see
  useEffect(() => useWorkspace.subscribe((s, old) => { if (s.refused > old.refused) openMembership('signals') }), [])
  return (
    <Dialog title="Membership" className="membership-dialog" open={open} onClose={closeMembership}>
      {data ? <Content data={data} why={data.role === 'visitor' ? why : null} /> : <Spinner label="Loading" />}
    </Dialog>
  )
}

function Content({ data, why }: { data: Membership; why: Why | null }) {
  const client = useQueryClient()
  const refresh = useRefreshBell()
  const [reason, setReason] = useState('')
  const act = useMutation({
    mutationFn: (f: () => Promise<Membership>) => f(),
    onSuccess: (now) => { client.setQueryData(['membership'], now); void refresh() },
    onError: () => client.invalidateQueries({ queryKey: ['membership'] }), // it was answered meanwhile
  })
  const { role, request } = data
  const waiting = role === 'visitor' && request?.state === 'waiting'
  const ask = (e: FormEvent) => { e.preventDefault(); if (reason.trim() && !act.isPending) act.mutate(() => api.askForMembership(reason)) }
  return (
    <div className="membership">
      {why && <p className="why"><Icon name="lock" />{whyText(why, data)}</p>}
      {role === 'admin' && <p>You are an administrator. You can do everything that members can, and have {space(data.admin_bytes)}.</p>}
      <div className="plans">
        <Plan of="visitor" now={role === 'visitor'} data={data} />
        <Plan of="member" now={role === 'member'} data={data} />
      </div>
      {act.error && <Notice tone="error">{act.error.message}</Notice>}
      {waiting && <Waiting request={request!} busy={act.isPending} withdraw={() => act.mutate(api.withdrawMembership)} />}
      {role === 'visitor' && !waiting && (
        <form onSubmit={ask}>
          {request?.state === 'declined' && <Notice tone="warning">An administrator declined your request on {date(request.decided_at!)}{request.answer ? `: ${request.answer}` : '.'}</Notice>}
          <label>What do you need it for?<textarea required rows={3} maxLength={1000} placeholder="For example your project, and how much data you have" value={reason} onChange={(e) => setReason(e.target.value)} /></label>
          <footer><span className="muted small">An administrator reads your request and answers it.</span><button type="submit" className="primary" disabled={!reason.trim() || act.isPending}>Ask for the membership</button></footer>
        </form>
      )}
    </div>
  )
}

function Plan({ of, now, data }: { of: 'visitor' | 'member'; now: boolean; data: Membership }) {
  return (
    <section className={`plan ${of}`} aria-label={ROLES[of]}>
      <header><h3>{ROLES[of]}</h3>{now && <span className="tag">You now</span>}</header>
      <p className="figures">
        <span><b>{space(data[LIMIT[of]])}</b> storage</span>
        <span><b>{signalsOf(of, data)}</b> signals at once</span>
      </p>
      <ul>
        {rights(data).slice(1).map(([what, visitor, member]) => {
          const value = of === 'visitor' ? visitor : member
          return <li key={what} className={value ? '' : 'without'}><Icon name={value ? 'check' : 'close'} size={15} /><span><span className="sr-only">{value ? 'Yes: ' : 'No: '}</span>{typeof value === 'string' ? `${what}: ${value.toLowerCase()}` : what}</span></li>
        })}
      </ul>
    </section>
  )
}

/** Where a request stands. */
function Waiting({ request, busy, withdraw }: { request: NonNullable<Membership['request']>; busy: boolean; withdraw: () => void }) {
  const mail = useNotifications().data?.mail
  const byMail = mail?.address && mail.topics.membership
  return (
    <div className="request-state" role="status">
      <ol>
        <li className="done"><Icon name="check" size={14} /><b>You asked</b><span>{date(request.created_at)}</span></li>
        <li className="now" aria-current="step"><i /><b>An administrator looks at it</b><span>All administrators know about it</span></li>
        <li><i /><b>You get the answer</b><span>Behind the bell{byMail ? `, and by e-mail to ${mail.address}` : ''}</span></li>
      </ol>
      <blockquote>{request.reason}</blockquote>
      <footer><button type="button" disabled={busy} onClick={withdraw}>Withdraw the request</button></footer>
    </div>
  )
}

/** On the page with all files: the answer of an administrator until it is closed, else what visitors can get. */
export function MembershipNotice() {
  const { data } = useMembership()
  if (!data) return null
  const answer = newAnswer(data)
  return answer ? <Answer data={data} answer={answer} /> : data.role === 'visitor' ? <VisitorCard data={data} /> : null
}

function Answer({ data, answer }: { data: Membership; answer: 'approved' | 'declined' }) {
  const client = useQueryClient()
  const refresh = useRefreshBell()
  const close = useMutation({ mutationFn: api.seenMembership, onSettled: () => Promise.all([client.invalidateQueries({ queryKey: ['membership'] }), refresh()]) })
  const { answer: text } = data.request!
  const member = answer === 'approved'
  return (
    <section className="visitor-card" role="status">
      <span className="badge"><Icon name={member ? 'star' : 'warning'} size={20} /></span>
      <div>
        <b>{member ? `You are ${data.role === 'admin' ? 'an administrator' : 'a member'} now` : 'An administrator declined your request for the membership'}</b>
        {text && <span>“{text}”</span>}
        {member && <span>You have {space(data[LIMIT[data.role]])}, and can create workspaces, share them, and keep recordings.</span>}
      </div>
      {!member && <button type="button" onClick={() => openMembership()}>Ask again</button>}
      <button type="button" disabled={close.isPending} onClick={() => close.mutate()}>Close</button>
    </section>
  )
}

/** Goes away for a month when it is closed. The menu of the account still has it. */
function VisitorCard({ data }: { data: Membership }) {
  const { data: usage } = useQuery({ queryKey: ['usage'], queryFn: api.usage })
  const { hidden, hide } = useCard()
  const waiting = data.request?.state === 'waiting'
  const full = !!usage && usage.own_bytes >= 0.8 * usage.quota_bytes
  if (waiting || (hidden && !full)) return null
  return (
    <section className="visitor-card">
      <span className="badge"><Icon name="star" size={20} /></span>
      <div>
        <b>{full ? 'Your storage is nearly full' : 'You use Meadas as a visitor'}</b>
        <span>Members get more: {gains(data).join(' · ')}.</span>
      </div>
      <button type="button" className="primary" onClick={() => openMembership()}>Become a member</button>
      {!full && <IconButton icon="close" label="Hide this for a month" onClick={hide} />}
    </section>
  )
}
