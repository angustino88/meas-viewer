import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { api } from '../../api/client'
import type { Notification, Topic } from '../../api/types'
import { formatBytes } from '../../shared/format'
import { Popup } from '../../shared/Popup'
import { leaveSettings } from '../../shared/settings'
import { Icon, Meter } from '../../shared/ui'
import { forgetFeedback } from '../feedback/state'
import { forgetUploads } from '../files/uploads'
import { useMe } from '../login/Login'
import { gains, ROLES, space } from '../membership/membership'
import { MEMBERSHIP, openMembership, useMembership } from '../membership/state'
import { flushSession } from '../workspace/session'
import { AboutButton } from './About'
import { AiAccess } from './AiToken'
import { TokensInAccount } from './MyTokens'
import { ABOUT, ago, initials, TOPICS, useNotifications, useRefreshBell } from './notifications'

/** At the end of the bar on every page: what is new, and what belongs to the person. */
export const UserMenu = () => <><Bell /><Account /></>

function Bell() {
  const client = useQueryClient()
  const [open, setOpen] = useState(false)
  const { data, refetch } = useNotifications()
  const read = useMutation({ mutationFn: api.readNotifications, onSettled: useRefreshBell() })
  const unread = data?.unread ?? 0
  const what = unread ? `${unread} ${unread === 1 ? 'new notification' : 'new notifications'}` : 'Nothing new'
  function show(x: Notification) {
    setOpen(false)
    if (!x.read) read.mutate([x.id])
    for (const key of ABOUT[x.topic]) void client.invalidateQueries({ queryKey: [key] })
    if (x.link === MEMBERSHIP) openMembership()
    else location.hash = x.link
  }
  return (
    <Popup open={open} onClose={() => setOpen(false)} width={380} button={
      <button type="button" className="icon-button bell" aria-label={`Notifications. ${what}`} title={what} aria-expanded={open} onClick={() => { if (!open) void refetch(); setOpen(!open) }}>
        <Icon name="bell" size={18} />{unread > 0 && <span className="news-count" aria-hidden="true">{unread > 99 ? '99+' : unread}</span>}
      </button>
    }>
      <section className="notifications" aria-label="Notifications">
        <header><h2>Notifications</h2>{unread > 0 && <button type="button" className="link" disabled={read.isPending} onClick={() => read.mutate(null)}>Mark all as read</button>}</header>
        {data?.items.length ? (
          <ul>
            {data.items.map((x) => (
              <li key={x.id}>
                <button type="button" className={x.read ? '' : 'unread'} onClick={() => show(x)}>
                  <Icon name={x.topic === 'membership' ? 'star' : x.topic === 'feedback' ? 'feedback' : 'share'} />
                  <span><b>{!x.read && <span className="sr-only">New: </span>}{x.title}</b>{x.text && <span className="text">{x.text}</span>}<time dateTime={x.at}>{ago(x.at)}</time></span>
                </button>
              </li>
            ))}
          </ul>
        ) : <p className="empty">You hear here when somebody shares something with you, asks you for something, or answers you.</p>}
      </section>
    </Popup>
  )
}

function Account() {
  const [open, setOpen] = useState(false)
  const user = useMe().data?.user
  if (!user) return null
  return (
    <Popup open={open} onClose={() => setOpen(false)} width={320} button={
      <button type="button" className="account-button" title={`${user.username}\n${ROLES[user.role]}`} aria-label={`Account of ${user.name}, ${ROLES[user.role]}`} aria-expanded={open} onClick={() => setOpen(!open)}>
        <Avatar name={user.name} /><span className="name">{user.name}</span><Icon name="down" size={13} />
      </button>
    }>
      <section className="account" aria-label="Your account">
        <header><Avatar name={user.name} large /><div><b className="name">{user.name}</b><span className="muted small name" title={user.username}>{user.username}</span></div><span className="tag">{ROLES[user.role]}</span></header>
        <Used />
        <MembershipOffer onOpen={() => setOpen(false)} />
        <AiAccess onOpen={() => setOpen(false)} />
        <TokensInAccount onOpen={() => setOpen(false)} />
        <Mails />
        <footer><AboutButton onOpen={() => setOpen(false)} /><SignOut /></footer>
      </section>
    </Popup>
  )
}

export const Avatar = ({ name, large = false }: { name: string; large?: boolean }) => <span className={`avatar ${large ? 'large' : ''}`} aria-hidden="true">{initials(name)}</span>

function Used() {
  const { data } = useQuery({ queryKey: ['usage'], queryFn: api.usage })
  if (!data) return null
  const part = data.quota_bytes ? data.own_bytes / data.quota_bytes : 1
  return (
    <div className="account-used">
      <span>Storage</span><span><b>{formatBytes(data.own_bytes)}</b> of {space(data.quota_bytes)}</span>
      <Meter part={part} />
    </div>
  )
}

/** Only for visitors, who may not know that there is more. */
function MembershipOffer({ onOpen }: { onOpen: () => void }) {
  const { data } = useMembership()
  if (data?.role !== 'visitor') return null
  const waiting = data.request?.state === 'waiting'
  const show = () => { onOpen(); openMembership() }
  return (
    <div className="account-offer">
      {waiting
        ? <><b>Your request is sent</b><span>An administrator will answer it.</span></>
        : <><b>Members can do more</b><span>{gains(data).slice(0, 3).join(', ')}.</span></>}
      <button type="button" className={waiting ? '' : 'primary'} onClick={show}>{waiting ? 'Show the request' : 'Become a member'}</button>
    </div>
  )
}

/** Nothing when this server does not send any. */
function Mails() {
  const refresh = useRefreshBell()
  const mail = useNotifications().data?.mail
  const choose = useMutation({ mutationFn: ({ topic, wanted }: { topic: Topic; wanted: boolean }) => api.chooseMail(topic, wanted), onSettled: refresh })
  if (!mail?.address) return null
  return (
    <fieldset className="account-mail">
      <legend>E-mails to {mail.address}</legend>
      {(Object.keys(mail.topics) as Topic[]).map((topic) => (
        <label key={topic} className="check">
          <input type="checkbox" disabled={choose.isPending} checked={choose.isPending && choose.variables.topic === topic ? choose.variables.wanted : mail.topics[topic]} onChange={(e) => choose.mutate({ topic, wanted: e.target.checked })} />{TOPICS[topic]}
        </label>
      ))}
      <span className="muted small">You only get one when you have not read it here within a minute.</span>
    </fieldset>
  )
}

function SignOut() {
  const client = useQueryClient()
  async function signOut() {
    forgetUploads()
    forgetFeedback()
    await Promise.all([flushSession(), leaveSettings()])
    await api.logout()
    location.hash = '#/'
    // Nothing of this user may stay visible for the next one.
    client.removeQueries({ predicate: (q) => !['auth-config', 'finish-login', 'me'].includes(q.queryKey[0] as string) })
    client.resetQueries({ queryKey: ['me'] })
  }
  return <button type="button" onClick={signOut}>Sign out</button>
}
