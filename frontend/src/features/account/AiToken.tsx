import { useMutation, useQueryClient } from '@tanstack/react-query'
import { type FormEvent, useEffect, useState } from 'react'
import { create } from 'zustand'
import { api } from '../../api/client'
import type { AiState } from '../../api/types'
import { formatCount } from '../../shared/format'
import { monthName } from '../../shared/money'
import { Dialog, Meter, Notice } from '../../shared/ui'
import { useAiState } from '../analysis/ai'
import { AiRequestDialog, MonthUse, showRequest } from './AiRequest'
import { AiUsageDialog, OwnTokens } from './AiUsage'
import { listenForGithub } from './github'
import { ago } from './notifications'
import { ending, howToBegin, limitReached, needsToken, tokenBody, TOKENS, whichToken } from './tokens'

/** The window is there once, over all pages. */
const useDialog = create<{ open: boolean }>()(() => ({ open: false }))
const close = () => useDialog.setState({ open: false })
export const showAiToken = () => useDialog.setState({ open: true })

/** In the account, only where there is an AI. */
export function AiAccess({ onOpen }: { onOpen: () => void }) {
  const state = useAiState(true)
  if (!state?.available) return null
  const what = needsToken(state) ? 'Enter' : 'Change'
  return (
    <div className="account-ai">
      <span>AI</span><span>{whichToken(state)}</span>
      <button type="button" className="link" aria-label={`${what} the AI token`} onClick={() => { onOpen(); showAiToken() }}>{what}</button>
      {state.uses === 'server' && <><Today day={state.day} /><MonthUse month={state.month} onOpen={onOpen} /></>}
      <OwnTokens state={state} onOpen={onOpen} />
    </div>
  )
}

/** Where people ask the AI: what they have to do before it answers */
export function TokenNeeded() {
  const state = useAiState()
  if (!state?.available) return null
  const limit = limitReached(state)
  if (limit) return <LimitReached state={state} of={limit} />
  if (!needsToken(state)) return null
  const words = howToBegin(state)
  return (
    <div className="token-needed">
      <div><b>{words.title}</b><span>{words.about}</span></div>
      <button type="button" className="primary" onClick={showAiToken}>{words.button}</button>
    </div>
  )
}

function LimitReached({ state, of }: { state: AiState; of: 'person' | 'team' }) {
  const waiting = state.month!.request?.state === 'waiting'
  const month = monthName(new Date().toISOString().slice(0, 10), false)
  return (
    <div className="token-needed">
      <div>
        <b>{of === 'person' ? `You have reached your AI limit for ${month}` : `Your team has reached its monthly limit for ${month}`}</b>
        <span>{of === 'team' ? 'A manager of your team can raise it. You can also use a personal token.' : waiting ? 'Your request is under review. You can also use a personal token.' : 'Request a higher limit from the managers of your team, or use a personal token.'}</span>
      </div>
      <button type="button" onClick={showAiToken}>Change token</button>
      {of === 'person' && <button type="button" className="primary" onClick={showRequest}>{waiting ? 'View request' : 'Request more'}</button>}
    </div>
  )
}

/** How much of the Meadas token this member has used, when there is a limit */
function Today({ day }: { day: AiState['day'] }) {
  if (!day) return null
  return (
    <span className="ai-today" title="Each day begins at 00:00 UTC">
      <span className="small">{day.used < day.limit ? 'You have used today' : 'Limit reached'}</span>
      <span className="small"><b>{formatCount(day.used)}</b> of {formatCount(day.limit)} tokens</span>
      <Meter part={day.used / day.limit} />
    </span>
  )
}

export function AiTokenDialog() {
  const { open } = useDialog()
  const state = useAiState()
  return (
    <>
      <Dialog title="AI token" className="ai-token-dialog" open={open} onClose={close}>{state?.available && <Content state={state} />}</Dialog>
      <AiUsageDialog />
      <AiRequestDialog />
    </>
  )
}

/** The page of GitHub opens beside this one, so that nothing is lost here. It ends in GithubReturn. */
function Github({ signedIn, model }: { signedIn: boolean; model: string }) {
  const client = useQueryClient()
  const [waits, setWaits] = useState(false)
  useEffect(() => listenForGithub(() => { client.invalidateQueries({ queryKey: ['ai'] }); close() }), [client])
  const begin = useMutation({
    mutationFn: async (tab: Window | null) => {
      try {
        const { page } = await api.beginGithub(model)
        if (!tab) throw new Error('Your browser has blocked the page of GitHub. Allow windows from Meadas, and try again.')
        tab.location.href = page
      } catch (e) {
        tab?.close()
        throw e
      }
    },
    onSuccess: () => setWaits(true),
  })
  // The tab has to open with the click. After the answer of the server, browsers would block it.
  const open = () => { setWaits(false); begin.mutate(window.open('about:blank', '_blank')) }
  return (
    <div className="github">
      <span>{signedIn ? 'You are signed in with GitHub. Your questions use your plan of GitHub Copilot.' : 'Your questions use your plan of GitHub Copilot. No token is required.'}</span>
      <button type="button" className={signedIn ? '' : 'primary'} disabled={begin.isPending} onClick={open}>{signedIn ? 'Sign in with another account' : 'Sign in with GitHub'}</button>
      {waits && <span className="muted small" role="status">Continue in the GitHub window. This window closes automatically after you sign in.</span>}
      {begin.error && <Notice tone="error">{begin.error.message}</Notice>}
    </div>
  )
}

function Content({ state }: { state: AiState }) {
  const client = useQueryClient()
  const { own, shared } = state
  const possible = state.providers.filter((x) => x.takes_own)
  const [mine, setMine] = useState(state.uses === 'own')
  const [provider, setProvider] = useState((possible.find((x) => x.name === own?.provider) ?? possible[0])?.name ?? '')
  const at = possible.find((x) => x.name === provider)
  const [token, setToken] = useState('')
  const [model, setModel] = useState(own?.model ?? '')
  const keep = (now: AiState) => { client.setQueryData(['ai'], now); close() }
  const save = useMutation({ mutationFn: () => mine ? api.saveAiToken(tokenBody(provider, token, model)) : api.useAiToken(false), onSuccess: keep })
  const remove = useMutation({ mutationFn: api.removeAiToken, onSuccess: () => keep({ ...state, own: null }) })
  const busy = save.isPending || remove.isPending
  const needed = !own || own.outdated || own.provider !== provider // a token never goes to another AI
  const github = !!at?.sign_in
  const error = save.error ?? remove.error
  const choose = (x: boolean) => { setMine(x); save.reset() }
  const change = (name: string) => { setProvider(name); setModel(name === own?.provider ? own.model : ''); save.reset() }
  function submit(e: FormEvent) {
    e.preventDefault()
    if (!busy) save.mutate()
  }
  return (
    <form className="ai-token" onSubmit={submit}>
      <p>{shared ? 'Select the token used for your questions to the AI.' : 'Your questions to the AI use a personal token.'}</p>
      <div className="choices" role="radiogroup" aria-label="Token in use">
        <div className="choice">
          <label>
            <input type="radio" name="ai-token" checked={mine} disabled={!possible.length} onChange={() => choose(true)} />
            <span className="about"><b>{TOKENS.own}</b><span className="muted">{possible.length ? 'Used only for your questions, with the limits of your own account' : 'Not possible here: the AI of this server does not use HTTPS, so others could read your token on the way'}</span></span>
          </label>
          {mine && (
            <div className="more">
              {own?.outdated && <Notice tone="warning">This server no longer supports the AI provider of your token. Enter another token.</Notice>}
              {possible.length > 1 ? (
                <label>AI<select value={provider} onChange={(e) => change(e.target.value)}>{possible.map((x) => <option key={x.name} value={x.name}>{x.name}</option>)}</select></label>
              ) : <span className="model"><span>AI</span><b>{provider}</b></span>}
              {github ? <Github signedIn={!needed} model={model.trim()} /> : <label>Token<input type="password" autoComplete="new-password" spellCheck={false} required={needed} value={token} placeholder={needed ? `The key issued by ${provider}` : `You have entered ${ending(own)}. Leave it empty to keep it`} onChange={(e) => setToken(e.target.value)} /></label>}
              <label>Model<input autoComplete="off" spellCheck={false} maxLength={180} value={model} placeholder={`${at?.model}, if you enter no other one`} onChange={(e) => setModel(e.target.value)} /></label>
              {own?.used_at && <span className="muted small">Last used: {ago(own.used_at)}</span>}
              <OwnTokens state={state} />
              <div className="promise">
                <h3>{github ? 'How your sign-in is protected' : 'How your token is protected'}</h3>
                <ul>
                  <li><b>Kept until you sign out</b>, at most {state.hours} hours.</li>
                  <li><b>Encrypted:</b> the key is part of your browser session. The token cannot be read from server files or backups.</li>
                  <li><b>Only for your own questions,</b> and only sent to {at?.host}.</li>
                  {github
                    ? <li><b>What you can do:</b> you can revoke access at any time on GitHub, in your settings under <b>Applications</b>.</li>
                    : <li><b>What you can do:</b> use a separate token for work with a spending limit. You can revoke it at your AI provider at any time.</li>}
                </ul>
              </div>
            </div>
          )}
        </div>
        {shared && (
          <div className="choice">
            <label>
              <input type="radio" name="ai-token" checked={!mine} onChange={() => choose(false)} />
              <span className="about"><b>{TOKENS[shared.kind]}</b><span className="muted">{shared.kind === 'team' ? 'Provided by your team' : state.month ? 'Provided by Meadas, and billed to your team' : 'Provided by Meadas'}</span></span>
            </label>
            {!mine && (
              <div className="more">
                <span className="model"><span>AI</span><b>{shared.host || 'No longer available'}</b></span>
                <span className="model"><span>Model</span><b>{shared.model}</b></span>
                <MonthUse month={state.month} onOpen={close} />
                <Today day={state.day} />
                {state.day && <span className="muted small">Each day begins at 00:00 UTC</span>}
              </div>
            )}
          </div>
        )}
      </div>
      {error && <Notice tone="error">{error.message}</Notice>}
      <footer>
        {own ? <button type="button" disabled={busy} onClick={() => remove.mutate()}>{own.provider && state.providers.find((x) => x.name === own.provider)?.sign_in ? 'Remove my sign-in' : 'Delete my token'}</button> : <span />}
        <button type="submit" className="primary" disabled={busy || (mine && needed && (github || !token.trim()))}>{save.isPending && mine ? 'Testing the token…' : 'Save'}</button>
      </footer>
    </form>
  )
}
