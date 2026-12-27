import { useMutation, useQueryClient } from '@tanstack/react-query'
import { type FormEvent, useState } from 'react'
import { create } from 'zustand'
import { api } from '../../api/client'
import type { AiState } from '../../api/types'
import { Dialog, Notice } from '../../shared/ui'
import { useAiState } from '../analysis/ai'
import { ending, tokenBody, whichToken } from './tokens'

/** The window is there once, over all pages. */
const useDialog = create<{ open: boolean }>()(() => ({ open: false }))
const close = () => useDialog.setState({ open: false })

/** In the account, only where there is an AI. */
export function AiAccess({ onOpen }: { onOpen: () => void }) {
  const state = useAiState()
  if (!state?.available) return null
  return (
    <div className="account-ai">
      <span>AI</span><span>{whichToken(state)}</span>
      <button type="button" className="link" aria-label="Change the AI token" onClick={() => { onOpen(); useDialog.setState({ open: true }) }}>Change</button>
    </div>
  )
}

export function AiTokenDialog() {
  const { open } = useDialog()
  const state = useAiState()
  return <Dialog title="AI token" className="ai-token-dialog" open={open} onClose={close}>{state?.available && <Content state={state} />}</Dialog>
}

function Content({ state }: { state: AiState }) {
  const client = useQueryClient()
  const { own } = state
  const [mine, setMine] = useState(own?.used ?? false)
  const [token, setToken] = useState('')
  const [model, setModel] = useState(own?.model ?? '')
  const keep = (now: AiState) => { client.setQueryData(['ai'], now); close() }
  const save = useMutation({ mutationFn: () => mine ? api.saveAiToken(tokenBody(token, model)) : api.useAiToken(false), onSuccess: keep })
  const remove = useMutation({ mutationFn: api.removeAiToken, onSuccess: () => keep({ ...state, own: null }) })
  const busy = save.isPending || remove.isPending
  const needed = !own || own.outdated
  const error = save.error ?? remove.error
  const choose = (x: boolean) => { setMine(x); save.reset() }
  function submit(e: FormEvent) {
    e.preventDefault()
    if (!busy) save.mutate()
  }
  return (
    <form className="ai-token" onSubmit={submit}>
      <p>Your questions go to the AI at <b>{state.host}</b>. Choose whose token pays for them.</p>
      <label className="choice"><input type="radio" name="ai-token" checked={!mine} onChange={() => choose(false)} /><span><b>Token of the server</b><span className="muted small">Everybody shares it and its limits. Model: {state.model}</span></span></label>
      <label className="choice"><input type="radio" name="ai-token" checked={mine} onChange={() => choose(true)} /><span><b>My own token</b><span className="muted small">Only for your questions, with your own limits</span></span></label>
      {mine && (
        <div className="own">
          {own?.outdated && <Notice tone="warning">The AI has another address since you have entered your token. Enter it again.</Notice>}
          <label>Token<input type="password" autoComplete="new-password" spellCheck={false} required={needed} value={token} placeholder={needed ? 'As you have got it for this AI' : `Saved: ${ending(own)}. Leave it empty to keep it`} onChange={(e) => setToken(e.target.value)} /></label>
          <label>Model<input autoComplete="off" spellCheck={false} maxLength={180} value={model} placeholder={`${state.model}, as on the server`} onChange={(e) => setModel(e.target.value)} /></label>
          <span className="muted small">The token is saved encrypted, and Meadas never shows it again. It is only sent to {state.host}. Meadas tries it with a very short question before it is saved.</span>
        </div>
      )}
      {error && <Notice tone="error">{error.message}</Notice>}
      <footer>
        {own ? <button type="button" disabled={busy} onClick={() => remove.mutate()}>Delete my token</button> : <span />}
        <button type="submit" className="primary" disabled={busy || (mine && needed && !token.trim())}>{save.isPending && mine ? 'Trying it…' : 'Save'}</button>
      </footer>
    </form>
  )
}
