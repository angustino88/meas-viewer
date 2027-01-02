import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { type ReactNode, useEffect } from 'react'
import { ApiError, api } from '../../api/client'
import type { AccessRequest } from '../../api/types'
import { Icon, Notice, Spinner } from '../../shared/ui'
import { useMe } from '../login/Login'
import { openTeamWindow, useMay } from '../teams/state'
import { choose, placeAddress } from './spaces'

/** Whether the workspace of a link can be opened. An administrator can open all of them, but only sees them in the list then. */
export function useLinkedSpace(id: string | null) {
  const client = useQueryClient()
  // Asked again and again, so that the page opens as soon as somebody has given access.
  const found = useQuery({ queryKey: ['workspaces', 'linked', id], queryFn: () => api.workspaces(id), enabled: id !== null, refetchInterval: 5000 })
  const there = found.data?.some((w) => w.id === id) ?? false
  useEffect(() => {
    if (!there || !id) return
    choose(id)
    for (const key of ['workspaces', 'measurements']) void client.invalidateQueries({ queryKey: [key], exact: true })
  }, [there, id, client])
  return { pending: id !== null && (found.isPending || there), missing: id !== null && found.isSuccess && !there }
}

/** Somebody has a link, but cannot open what it leads to. The page that shows this looks again by itself. */
export function NoAccess({ what, of }: { what: string; of: { workspace_id: string } | { measurement_id: string } }) {
  const ask = useMutation({ mutationFn: () => api.askForAccess(of) })
  return (
    <div className="center no-access">
      <Icon name="share" size={32} />
      <h2>You cannot open {what}</h2>
      {ask.isSuccess
        ? <p role="status"><b>Your request for access has been sent.</b> This page opens automatically once access is granted. You can also return later.</p>
        : <p>It no longer exists or has not been shared with you.</p>}
      {ask.error && <Notice tone="error">{ask.error.message}</Notice>}
      <div>
        {!ask.isSuccess && <button type="button" className="primary" disabled={ask.isPending} onClick={() => ask.mutate()}>Request access</button>}
        <a className="button" href="#/">All files</a>
      </div>
    </div>
  )
}

/** What only administrators can open. Somebody else can have its address too. */
export function ForAdmins({ children }: { children: ReactNode }) {
  if (useMe().data?.user?.role === 'admin') return children
  return (
    <div className="center no-access">
      <Icon name="warning" size={32} />
      <h2>You cannot open this page</h2>
      <p>Only administrators can open it.</p>
      <div><a className="button" href="#/">All files</a></div>
    </div>
  )
}

/** The link of a workspace that lets people in. */
export function JoinSpace({ id, link }: { id: string; link: string }) {
  const client = useQueryClient()
  const join = useMutation({
    mutationFn: () => api.joinWorkspace(id, link),
    onSuccess: async () => {
      choose(id, null)
      await Promise.all(['workspaces', 'measurements'].map((key) => client.invalidateQueries({ queryKey: [key], refetchType: 'all' })))
      location.replace(placeAddress(id)) // "back" shall not join again
    },
  })
  const { mutate } = join
  useEffect(() => mutate(), [mutate, id, link])
  if (!join.error) return <div className="center"><Spinner label="Opening the workspace" /></div>
  if (join.error instanceof ApiError && join.error.status === 404) return <NoAccess what="this workspace" of={{ workspace_id: id }} />
  return <div className="center"><Notice tone="error">{join.error.message}</Notice><a href="#/">Back to all files</a></div>
}

/** What others ask me about the workspaces that I can share. */
export function AccessRequests() {
  const client = useQueryClient()
  const { data } = useQuery({ queryKey: ['access-requests'], queryFn: api.accessRequests, refetchInterval: 15_000 })
  const answer = useMutation({
    mutationFn: ({ x, give }: { x: AccessRequest; give: 'view' | 'edit' | null }): Promise<unknown> => (give ? api.shareWorkspace(x.workspace_id, x.username, give === 'edit') : api.refuseAccess(x.workspace_id, x.user_id)),
    onSettled: () => Promise.all(['access-requests', 'workspaces', 'members', 'notifications'].map((key) => client.invalidateQueries({ queryKey: [key] }))),
  })
  const sharing = useMay('share')
  if (!data?.length) return null
  const button = (x: AccessRequest, text: ReactNode, give: 'view' | 'edit' | null) => <button type="button" disabled={answer.isPending} title={give && !sharing ? 'Sharing requires a team' : undefined} onClick={() => (give && !sharing ? openTeamWindow('share') : answer.mutate({ x, give }))}>{text}</button>
  return (
    <section className="access-requests" aria-label="Access requests">
      {data.map((x) => (
        <div key={`${x.workspace_id} ${x.user_id}`}>
          <Icon name="share" />
          <span title={x.username}><b>{x.name}</b> requests access to <b>{x.workspace}</b>{x.filename && <>, to open {x.filename}</>}</span>
          <span className="spacer" />
          {button(x, 'Can view', 'view')}{button(x, 'Can edit', 'edit')}{button(x, 'Decline', null)}
        </div>
      ))}
      {answer.error && <Notice tone="error">{answer.error.message}</Notice>}
    </section>
  )
}
