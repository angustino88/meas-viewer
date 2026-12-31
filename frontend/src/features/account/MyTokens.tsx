import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { type FormEvent, type ReactNode, useState } from 'react'
import { create } from 'zustand'
import { api } from '../../api/client'
import type { AccessTokens, TokenServer } from '../../api/types'
import { Dialog, Notice } from '../../shared/ui'
import { useMe } from '../login/Login'
import { ago } from './notifications'
import { aboutToken, alwaysWrites, howManyTokens } from './tokens'

const KEY = ['access-tokens']
const idOf = (x: TokenServer) => `${x.service} ${x.address}`

/** The window is there once, over all pages. `edit`: the server whose form is open. */
const useDialog = create<{ open: boolean; edit: string | null }>()(() => ({ open: false, edit: null }))
const edit = (id: string | null) => useDialog.setState({ edit: id })
/** `x`: the server for which somebody needs one now */
export const openTokens = (x?: TokenServer) => useDialog.setState({ open: true, edit: x ? idOf(x) : null })

/** `now`: asked again, because another browser can have changed them */
export const useTokens = (now = false) => useQuery({ queryKey: KEY, queryFn: api.accessTokens, staleTime: Infinity, refetchOnMount: now ? 'always' : true }).data
export const useRefreshTokens = () => { const client = useQueryClient(); return () => void client.invalidateQueries({ queryKey: KEY }) }

/** Whether people can ask about tickets, and those Jira for which this person has a token. */
export function useJira() {
  const available = useQuery({ queryKey: ['jira'], queryFn: api.jira, staleTime: Infinity }).data?.available ?? false
  const servers = useTokens()?.servers.filter((x) => x.service === 'jira') ?? []
  return { available: available && servers.length > 0, possible: servers.filter((x) => x.allowed), ready: servers.some((x) => x.allowed && x.own?.works) }
}

/** In the account, only where there is a server for them. */
export function TokensInAccount({ onOpen }: { onOpen: () => void }) {
  const state = useTokens(true)
  if (!state?.servers.length) return null
  return (
    <div className="account-ai">
      <span>My tokens</span><span>{howManyTokens(state.servers)}</span>
      <button type="button" className="link" aria-label="Show my tokens" onClick={() => { onOpen(); openTokens() }}>{state.servers.some((x) => x.own) ? 'Change' : 'Enter'}</button>
    </div>
  )
}

export function MyTokensDialog() {
  const { open } = useDialog()
  const state = useTokens()
  return <Dialog title="My tokens" className="ai-token-dialog my-tokens-dialog" open={open} onClose={() => useDialog.setState({ open: false, edit: null })}>{state && <Content state={state} />}</Dialog>
}

function Content({ state }: { state: AccessTokens }) {
  const client = useQueryClient()
  const open = useDialog((s) => s.edit)
  const remove = useMutation({ mutationFn: (x: TokenServer) => api.removeAccessToken(x.service, x.address), onSuccess: () => client.invalidateQueries({ queryKey: KEY }) })
  return (
    <div className="my-tokens">
      <p>With your own token, Meadas reads tickets and source code that you can read there yourself. It never changes anything there.</p>
      <ul>
        {state.servers.map((x) => (
          <li key={idOf(x)}>
            <div className="my-token">
              <div><b>{x.host}</b><span className="muted small">{aboutToken(x)}{x.own?.works && ` · used ${ago(x.own.used_at)}`}</span></div>
              {x.allowed && open !== idOf(x) && <button type="button" aria-label={`${x.own ? 'Change' : 'Enter'} the token for ${x.host}`} onClick={() => edit(idOf(x))}>{x.own ? 'Change' : 'Enter'}</button>}
              {x.own && <button type="button" aria-label={`Delete the token for ${x.host}`} disabled={remove.isPending} onClick={() => remove.mutate(x)}>Delete</button>}
            </div>
            {x.allowed && open === idOf(x) && <TokenForm x={x} hours={state.hours} days={state.unused_days} />}
          </li>
        ))}
      </ul>
      {remove.error && <Notice tone="error">{remove.error.message}</Notice>}
    </div>
  )
}

const Link = ({ to, children }: { to: string; children: ReactNode }) => <a href={to} target="_blank" rel="noopener noreferrer">{children}</a>
const ATLASSIAN = 'https://id.atlassian.com/manage-profile/security/api-tokens'

function HowTo({ x, keep }: { x: TokenServer; keep: boolean }) {
  if (x.cloud) return keep
    ? <>In your Atlassian account, under <Link to={ATLASSIAN}>API tokens</Link>, click <b>Create API token with scopes</b>. Choose Jira, and only the scope <b>read:jira-work</b>.</>
    : <>In your Atlassian account, under <Link to={ATLASSIAN}>API tokens</Link>, click <b>Create API token</b>.</>
  if (x.service === 'jira') return <>In Jira, click your picture, then <b>Profile</b>, <b>Personal Access Tokens</b> and <b>Create token</b>.</>
  if (x.address === 'github.com') return <>In GitHub, make a <Link to="https://github.com/settings/personal-access-tokens/new">fine-grained token</Link>. Choose your repositories, and only the permission <b>Contents: Read-only</b>.</>
  if (x.address === 'bitbucket.org') return <>In your Atlassian account, under <Link to={ATLASSIAN}>API tokens</Link>, click <b>Create API token with scopes</b>. Choose Bitbucket, and only the scope <b>read:repository:bitbucket</b>.</>
  return <>In GitHub Enterprise, make a fine-grained token with <b>Contents: Read-only</b>. In Bitbucket Data Center, make an HTTP access token with <b>Repository read</b>.</>
}

function TokenForm({ x, hours, days }: { x: TokenServer; hours: number; days: number }) {
  const client = useQueryClient()
  const name = useMe().data?.user?.username ?? ''
  const [token, setToken] = useState('')
  const [email, setEmail] = useState(x.own?.email || (name.includes('@') ? name : ''))
  const [repository, setRepository] = useState('')
  const writes = alwaysWrites(x)
  const [keep, setKeep] = useState(x.can_keep && (!writes || !!x.own?.kept))
  const [rights, setRights] = useState(false) // what the token can do
  const [agreed, setAgreed] = useState(false)
  const git = x.service === 'git'
  const save = useMutation({
    mutationFn: () => api.saveAccessToken({ service: x.service, address: x.address, token: token.trim(), email: email.trim(), repository: repository.trim(), keep, agreed: keep && rights && agreed }),
    onSuccess: (now) => { client.setQueryData(KEY, now); edit(null) },
  })
  const missing = !token.trim() || (git && !repository.trim()) || (keep && !(rights && agreed))
  function submit(e: FormEvent) {
    e.preventDefault()
    if (!save.isPending && !missing) save.mutate()
  }
  const choose = (to: boolean) => { setKeep(to); save.reset() }
  return (
    <form className="token-form" onSubmit={submit}>
      {x.can_keep ? (
        <fieldset>
          <legend>How long Meadas keeps it</legend>
          <label className="check"><input type="radio" name="keep" checked={keep} onChange={() => choose(true)} /> <span>For all my browsers, until I delete it</span></label>
          <label className="check"><input type="radio" name="keep" checked={!keep} onChange={() => choose(false)} /> <span>Only in this browser, until I sign out, at most {hours} hours</span></label>
        </fieldset>
      ) : <p className="muted small">Meadas keeps it only in this browser, until you sign out, at most {hours} hours.{writes && ' This Jira has no tokens that can only read.'}</p>}
      <p className="small"><b>How to make one:</b> <HowTo x={x} keep={keep} /> Give it an end date.</p>
      {x.cloud && <label>E-mail address in Jira<input type="email" autoComplete="off" spellCheck={false} required maxLength={255} value={email} onChange={(e) => setEmail(e.target.value)} /></label>}
      <label>Token<input type="password" autoComplete="new-password" spellCheck={false} required value={token} onChange={(e) => setToken(e.target.value)} /></label>
      {git && <label>A repository that it can read<input autoComplete="off" spellCheck={false} required maxLength={2000} value={repository} placeholder={`https://${x.address}/owner/name`} onChange={(e) => setRepository(e.target.value)} /></label>}
      {git && <p className="muted small">Meadas tries the token there, and refuses one that can also write into it.</p>}
      {keep && (
        <div className="promise">
          <h3>What you agree to</h3>
          <ul>
            <li>This server keeps the token <b>encrypted</b>. The key is not in the database, so a backup of the database opens no token.</li>
            <li><b>Nobody can read it in Meadas</b>, also no administrator. Somebody who controls the whole server could.</li>
            <li>It is <b>only used for you</b>, and only sent to {x.cloud ? 'your Jira at Atlassian' : x.host}. The AI never gets it.</li>
            {writes && <li><b>It can also change tickets,</b> because this Jira has no tokens that can only read. Meadas only reads with it, but somebody who controls the whole server could change tickets in your name.</li>}
            <li>It is deleted when you click <b>Delete</b>, or when it was not used for {days} days.</li>
          </ul>
          <label className="check"><input type="checkbox" checked={rights} onChange={(e) => setRights(e.target.checked)} /> <span>{writes ? 'I know that this token can also change tickets' : 'This token can only read'}</span></label>
          <label className="check"><input type="checkbox" checked={agreed} onChange={(e) => setAgreed(e.target.checked)} /> <span>I agree that this server keeps my token</span></label>
        </div>
      )}
      {save.error && <Notice tone="error">{save.error.message}</Notice>}
      <footer>
        <button type="button" onClick={() => edit(null)}>Cancel</button>
        <button type="submit" className="primary" disabled={save.isPending || missing}>{save.isPending ? 'Trying it…' : 'Save'}</button>
      </footer>
    </form>
  )
}
