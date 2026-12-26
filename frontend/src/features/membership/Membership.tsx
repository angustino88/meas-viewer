import { useMutation, useQueryClient } from '@tanstack/react-query'
import { type FormEvent, type ReactNode, useEffect, useState } from 'react'
import { api } from '../../api/client'
import type { Membership, UserRole } from '../../api/types'
import { formatBytes } from '../../shared/format'
import { Dialog, Icon, Notice, Spinner } from '../../shared/ui'
import { useMe } from '../login/Login'
import { buttonText, LIMIT, newAnswer, ROLES } from './membership'
import { closeMembership, openMembership, useMembership, useMembershipDialog } from './state'

const date = (text: string) => new Date(text).toLocaleDateString('en-GB', { dateStyle: 'medium' })

/** Next to the name of a visitor. */
export function MembershipButton() {
  const { data } = useMembership()
  const text = data && buttonText(data)
  return text ? <button type="button" title="What visitors and members can do" onClick={openMembership}><Icon name="star" /> {text}</button> : null
}

/** Stands where members have something that visitors do not have. */
export const MembersOnly = ({ children }: { children: ReactNode }) => (
  <div className="members-only"><Icon name="star" /><span>{children}</span><button type="button" onClick={openMembership}>Become a member</button></div>
)

/** The same as in README.md and in services/roles.py. */
const RIGHTS: [what: string, visitor: ReactNode, member: ReactNode][] = [
  ['Upload, analyze, compare and export recordings', true, true],
  ['Work in workspaces that others share', true, true],
  ['Own workspaces', '1', 'Up to 100'],
  ['Share workspaces and recordings with others', false, true],
  ['Keep recordings with a pin', false, true],
  ['Suggestions of the AI, if this server has one', false, true],
]
const shown = (x: ReactNode) => (x === true ? <span role="img" aria-label="Yes" className="good"><Icon name="check" /></span> : x === false ? <span className="muted" aria-label="No">–</span> : x)

/** What each role can do in the whole tool. */
export function RoleTable({ limits, roles }: { limits: Membership; roles: UserRole[] }) {
  return (
    <table>
      <thead><tr><th>In the whole tool</th>{roles.map((x) => <th key={x}>{ROLES[x]}</th>)}</tr></thead>
      <tbody>
        <tr><td>Storage for all own workspaces together</td>{roles.map((x) => <td key={x}>{formatBytes(limits[LIMIT[x]])}</td>)}</tr>
        {RIGHTS.map(([what, visitor, member]) => <tr key={what}><td>{what}</td>{roles.map((x) => <td key={x}>{shown(x === 'visitor' ? visitor : member)}</td>)}</tr>)}
      </tbody>
    </table>
  )
}

/** The window to ask for the membership. It also notices when the role has changed, because it is on every page. */
export function MembershipDialog() {
  const client = useQueryClient()
  const open = useMembershipDialog((s) => s.open)
  const { data } = useMembership()
  const role = useMe().data?.user.role
  const other = !!data && !!role && data.role !== role
  useEffect(() => {
    if (other) for (const key of ['me', 'ai', 'usage', 'workspaces', 'measurements']) void client.invalidateQueries({ queryKey: [key] })
  }, [other, client])
  return (
    <Dialog title="Membership" className="membership-dialog" open={open} onClose={closeMembership}>
      {data ? <Content data={data} /> : <Spinner label="Loading" />}
    </Dialog>
  )
}

function Content({ data }: { data: Membership }) {
  const client = useQueryClient()
  const [reason, setReason] = useState('')
  const act = useMutation({
    mutationFn: (f: () => Promise<Membership>) => f(),
    onSuccess: (now) => client.setQueryData(['membership'], now),
    onError: () => client.invalidateQueries({ queryKey: ['membership'] }), // it was answered meanwhile
  })
  const { role, request } = data
  const ask = (e: FormEvent) => { e.preventDefault(); if (reason.trim() && !act.isPending) act.mutate(() => api.askForMembership(reason)) }
  return (
    <div className="membership">
      <p>{role === 'visitor' ? 'You are a visitor. You can upload and analyze your own recordings. Members can do more.' : `You are ${role === 'admin' ? 'an administrator' : 'a member'}.`}</p>
      <RoleTable limits={data} roles={['visitor', 'member']} />
      {act.error && <Notice tone="error">{act.error.message}</Notice>}
      {role === 'visitor' && (request?.state === 'waiting' ? (
        <>
          <p role="status"><b>You asked on {date(request.created_at)}. An administrator will answer.</b> You then find the answer on the page with all files. There is no e-mail.</p>
          <blockquote>{request.reason}</blockquote>
          <footer><button type="button" disabled={act.isPending} onClick={() => act.mutate(api.withdrawMembership)}>Withdraw the request</button></footer>
        </>
      ) : (
        <form onSubmit={ask}>
          {request?.state === 'declined' && <Notice tone="warning">An administrator declined your request on {date(request.decided_at!)}{request.answer ? `: ${request.answer}` : '.'}</Notice>}
          <label>What do you need it for?<textarea required rows={3} maxLength={1000} placeholder="For example your project, and how much data you have" value={reason} onChange={(e) => setReason(e.target.value)} /></label>
          <footer><button type="submit" className="primary" disabled={!reason.trim() || act.isPending}>Ask for the membership</button></footer>
        </form>
      ))}
    </div>
  )
}

/** The answer of an administrator, until the person has closed it. */
export function MembershipNotice() {
  const client = useQueryClient()
  const { data } = useMembership()
  const close = useMutation({ mutationFn: api.seenMembership, onSettled: () => client.invalidateQueries({ queryKey: ['membership'] }) })
  const answer = data && newAnswer(data)
  if (!answer) return null
  const { answer: text } = data.request!
  return (
    <div className="members-only" role="status">
      <Icon name={answer === 'approved' ? 'star' : 'warning'} />
      <span>
        {answer === 'approved'
          ? <><b>You are {data.role === 'admin' ? 'an administrator' : 'a member'} now.</b> You have {formatBytes(data[LIMIT[data.role]])}, and can create workspaces, share them, and keep recordings.</>
          : <b>An administrator declined your request for the membership.</b>}
        {text && ` “${text}”`}
      </span>
      {answer === 'declined' && <button type="button" onClick={openMembership}>Show</button>}
      <button type="button" disabled={close.isPending} onClick={() => close.mutate()}>Close</button>
    </div>
  )
}
