import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { type FormEvent, useState } from 'react'
import { create } from 'zustand'
import { api } from '../../api/client'
import type { JiraState } from '../../api/types'
import { Dialog, Notice } from '../../shared/ui'
import { useMe } from '../login/Login'
import { ending, whichJira } from './tokens'

/** The window is there once, over all pages. */
const useDialog = create<{ open: boolean }>()(() => ({ open: false }))
const close = () => useDialog.setState({ open: false })
export const openJiraToken = () => useDialog.setState({ open: true })

/** `now`: asked again, because the token goes with the sign-in */
export const useJira = (now = false) => useQuery({ queryKey: ['jira'], queryFn: api.jira, staleTime: Infinity, refetchOnMount: now ? 'always' : true }).data

/** In the account, only where there is a Jira. */
export function JiraAccess({ onOpen }: { onOpen: () => void }) {
  const state = useJira(true)
  if (!state?.available) return null
  return (
    <div className="account-ai">
      <span>Jira</span><span>{whichJira(state)}</span>
      {state.allowed && <button type="button" className="link" aria-label="Change the Jira token" onClick={() => { onOpen(); openJiraToken() }}>{state.own ? 'Change' : 'Enter'}</button>}
    </div>
  )
}

export function JiraTokenDialog() {
  const { open } = useDialog()
  const state = useJira()
  return <Dialog title="Jira token" className="ai-token-dialog jira-token-dialog" open={open} onClose={close}>{state?.available && <Content state={state} />}</Dialog>
}

function Content({ state }: { state: JiraState }) {
  const client = useQueryClient()
  const name = useMe().data?.user?.username ?? ''
  const { own, host, cloud } = state
  const [token, setToken] = useState('')
  const [email, setEmail] = useState(own?.email || (name.includes('@') ? name : ''))
  const keep = (now: JiraState) => { client.setQueryData(['jira'], now); close() }
  const save = useMutation({ mutationFn: () => api.saveJiraToken({ token: token.trim(), email: email.trim() }), onSuccess: keep })
  const remove = useMutation({ mutationFn: api.removeJiraToken, onSuccess: () => keep({ ...state, own: null }) })
  const busy = save.isPending || remove.isPending
  const error = save.error ?? remove.error
  function submit(e: FormEvent) {
    e.preventDefault()
    if (!busy) save.mutate()
  }
  return (
    <form className="ai-token jira-token" onSubmit={submit}>
      <p>With a token, the assistant can read the tickets on <b>{host}</b> that you can read there yourself. It never changes them.</p>
      {own?.outdated && <Notice tone="warning">Jira has another address since you have entered your token. Enter it again.</Notice>}
      {cloud && <label>E-mail address in Jira<input type="email" autoComplete="off" spellCheck={false} required maxLength={255} value={email} onChange={(e) => setEmail(e.target.value)} /></label>}
      <label>Token<input type="password" autoComplete="new-password" spellCheck={false} required value={token} placeholder={own && !own.outdated ? `You have entered ${ending(own)}` : ''} onChange={(e) => setToken(e.target.value)} /></label>
      <p className="muted small">{cloud
        ? <>You make one in your Atlassian account under <a href="https://id.atlassian.com/manage-profile/security/api-tokens" target="_blank" rel="noopener noreferrer">API tokens</a>: click <b>Create API token</b>, not the one with scopes.</>
        : <>You make one in Jira: click your picture, then <b>Profile</b>, <b>Personal Access Tokens</b> and <b>Create token</b>.</>}</p>
      <div className="promise">
        <h3>How your token is protected</h3>
        <ul>
          <li><b>Kept until you sign out</b>, at most {state.hours} hours.</li>
          <li><b>Encrypted:</b> the key is in the sign-in of your browser. Nobody can read it from the files or a backup of the server.</li>
          <li><b>Only for tickets that you choose,</b> and only sent to {host}. The AI never gets it.</li>
        </ul>
      </div>
      {error && <Notice tone="error">{error.message}</Notice>}
      <footer>
        {own ? <button type="button" disabled={busy} onClick={() => remove.mutate()}>Delete my token</button> : <span />}
        <button type="submit" className="primary" disabled={busy || !token.trim()}>{save.isPending ? 'Trying it…' : 'Save'}</button>
      </footer>
    </form>
  )
}
