import { useMutation, useQueryClient } from '@tanstack/react-query'
import { type FormEvent, useState } from 'react'
import { create } from 'zustand'
import { api } from '../../api/client'
import type { AiState } from '../../api/types'
import { formatCount } from '../../shared/format'
import { Dialog, Meter, Notice } from '../../shared/ui'
import { useAiState } from '../analysis/ai'
import { AiUsageDialog, OwnTokens } from './AiUsage'
import { ago } from './notifications'
import { ending, needsToken, tokenBody, whichToken } from './tokens'

/** The window is there once, over all pages. */
const useDialog = create<{ open: boolean }>()(() => ({ open: false }))
const close = () => useDialog.setState({ open: false })
const show = () => useDialog.setState({ open: true })

/** In the account, only where there is an AI. */
export function AiAccess({ onOpen }: { onOpen: () => void }) {
  const state = useAiState(true)
  if (!state?.available) return null
  const what = needsToken(state) ? 'Enter' : 'Change'
  return (
    <div className="account-ai">
      <span>AI</span><span>{whichToken(state)}</span>
      <button type="button" className="link" aria-label={`${what} the AI token`} onClick={() => { onOpen(); show() }}>{what}</button>
      {state.uses === 'server' && <Today day={state.day} />}
      <OwnTokens state={state} onOpen={onOpen} />
    </div>
  )
}

/** Where people ask the AI, before they can do it */
export function TokenNeeded() {
  const state = useAiState()
  if (!state || !needsToken(state)) return null
  return (
    <div className="token-needed">
      <div><b>Enter your own token for the AI first</b><span>{state.server ? 'Your questions use it, and nobody else can. You can also choose the token of the server.' : 'Your questions use it, and nobody else can.'}</span></div>
      <button type="button" className="primary" onClick={show}>Enter my token</button>
    </div>
  )
}

/** How much of the token of the server this member has used, when there is a limit */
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
    </>
  )
}

function Content({ state }: { state: AiState }) {
  const client = useQueryClient()
  const { own, server } = state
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
  const error = save.error ?? remove.error
  const choose = (x: boolean) => { setMine(x); save.reset() }
  const change = (name: string) => { setProvider(name); setModel(name === own?.provider ? own.model : ''); save.reset() }
  function submit(e: FormEvent) {
    e.preventDefault()
    if (!busy) save.mutate()
  }
  return (
    <form className="ai-token" onSubmit={submit}>
      <p>{server ? 'Choose whose token is used for your questions to the AI.' : 'Your questions to the AI use your own token.'}</p>
      <div className="choices" role="radiogroup" aria-label="Whose token is used">
        <div className="choice">
          <label>
            <input type="radio" name="ai-token" checked={mine} disabled={!possible.length} onChange={() => choose(true)} />
            <span className="about"><b>My own token</b><span className="muted">{possible.length ? 'Only for your questions, with its own limits' : 'Not possible here: the AI of this server does not use HTTPS, so others could read your token on the way'}</span></span>
          </label>
          {mine && (
            <div className="more">
              {own?.outdated && <Notice tone="warning">This server does not use the AI of your token any more. Enter another token.</Notice>}
              {possible.length > 1 ? (
                <label>AI<select value={provider} onChange={(e) => change(e.target.value)}>{possible.map((x) => <option key={x.name} value={x.name}>{x.name}</option>)}</select></label>
              ) : <span className="model"><span>AI</span><b>{provider}</b></span>}
              <label>Token<input type="password" autoComplete="new-password" spellCheck={false} required={needed} value={token} placeholder={needed ? `As you have got it for ${provider}` : `You have entered ${ending(own)}. Leave it empty to keep it`} onChange={(e) => setToken(e.target.value)} /></label>
              <label>Model<input autoComplete="off" spellCheck={false} maxLength={180} value={model} placeholder={`${at?.model}, if you enter no other one`} onChange={(e) => setModel(e.target.value)} /></label>
              {own?.used_at && <span className="muted small">Last used: {ago(own.used_at)}</span>}
              <OwnTokens state={state} />
              <div className="promise">
                <h3>How your token is protected</h3>
                <ul>
                  <li><b>Kept until you sign out</b>, at most {state.hours} hours.</li>
                  <li><b>Encrypted:</b> the key is in the sign-in of your browser. Nobody can read it from the files or a backup of the server.</li>
                  <li><b>Only for your own questions,</b> and only sent to {at?.host}.</li>
                  <li><b>What you can do:</b> use a separate token for work with a spending limit. You can revoke it at your AI provider at any time.</li>
                </ul>
              </div>
            </div>
          )}
        </div>
        {server && (
          <div className="choice">
            <label>
              <input type="radio" name="ai-token" checked={!mine} onChange={() => choose(false)} />
              <span className="about"><b>Token of the server</b><span className="muted">Provided by Meadas</span></span>
            </label>
            {!mine && (
              <div className="more">
                <span className="model"><span>AI</span><b>{server.host}</b></span>
                <span className="model"><span>Model</span><b>{server.model}</b></span>
                <Today day={state.day} />
                {state.day && <span className="muted small">Each day begins at 00:00 UTC</span>}
              </div>
            )}
          </div>
        )}
      </div>
      {error && <Notice tone="error">{error.message}</Notice>}
      <footer>
        {own ? <button type="button" disabled={busy} onClick={() => remove.mutate()}>Delete my token</button> : <span />}
        <button type="submit" className="primary" disabled={busy || (mine && needed && !token.trim())}>{save.isPending && mine ? 'Trying it…' : 'Save'}</button>
      </footer>
    </form>
  )
}
