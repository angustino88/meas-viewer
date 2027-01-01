import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { type ReactNode, useEffect } from 'react'
import { ApiError, api } from '../../api/client'
import type { AccessRequest } from '../../api/types'
import { Icon, Notice, Spinner } from '../../shared/ui'
import { useMe } from '../login/Login'
import { openMembership, useMay } from '../membership/state'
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
        ? <p role="status"><b>The owner was asked.</b> This page opens by itself when you get access. You can also come back later.</p>
        : <p>It does not exist any more, or nobody has shared it with you yet.</p>}
      {ask.error && <Notice tone="error">{ask.error.message}</Notice>}
      <div>
        {!ask.isSuccess && <button type="button" className="primary" disabled={ask.isPending} onClick={() => ask.mutate()}>Ask for access</button>}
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

/** What others ask the owner of a workspace. */
export function AccessRequests() {
  const client = useQueryClient()
  const { data } = useQuery({ queryKey: ['access-requests'], queryFn: api.accessRequests, refetchInterval: 15_000 })
  const answer = useMutation({
    mutationFn: ({ x, give }: { x: AccessRequest; give: 'view' | 'edit' | null }): Promise<unknown> => (give ? api.shareWorkspace(x.workspace_id, x.username, give === 'edit') : api.refuseAccess(x.workspace_id, x.user_id)),
    onSettled: () => Promise.all(['access-requests', 'workspaces', 'members', 'notifications'].map((key) => client.invalidateQueries({ queryKey: [key] }))),
  })
  const sharing = useMay('share')
  if (!data?.length) return null
  const button = (x: AccessRequest, text: ReactNode, give: 'view' | 'edit' | null) => <button type="button" disabled={answer.isPending} title={give && !sharing ? 'Only members can share' : undefined} onClick={() => (give && !sharing ? openMembership('share') : answer.mutate({ x, give }))}>{text}</button>
  return (
    <section className="access-requests" aria-label="People who ask for access">
      {data.map((x) => (
        <div key={`${x.workspace_id} ${x.user_id}`}>
          <Icon name="share" />
          <span title={x.username}><b>{x.name}</b> asks for access to <b>{x.workspace}</b>{x.filename && <>, to open {x.filename}</>}</span>
          <span className="spacer" />
          {button(x, 'Can view', 'view')}{button(x, 'Can edit', 'edit')}{button(x, 'No', null)}
        </div>
      ))}
      {answer.error && <Notice tone="error">{answer.error.message}</Notice>}
    </section>
  )
}
