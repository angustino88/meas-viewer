import { useMutation, useQueryClient } from '@tanstack/react-query'
import { type FormEvent, useState } from 'react'
import { create } from 'zustand'
import { api } from '../../api/client'
import type { AiState } from '../../api/types'
import { formatMoney, monthName, readAmount } from '../../shared/money'
import { Dialog, Meter, Notice } from '../../shared/ui'
import { useAiState } from '../analysis/ai'

type Month = NonNullable<AiState['month']>

/** The window is there once, over all pages. */
const useDialog = create<{ open: boolean }>()(() => ({ open: false }))
const close = () => useDialog.setState({ open: false })
export const showRequest = () => useDialog.setState({ open: true })

/** What the Meadas token has cost this member in this month */
export function MonthUse({ month, onOpen }: { month: AiState['month']; onOpen?: () => void }) {
  if (!month) return null
  const { used, limit, currency, request } = month
  return (
    <span className="ai-today">
      <span className="small">This month</span>
      <span className="small"><b>{formatMoney(used, currency)}</b>{limit !== null && ` of ${formatMoney(limit, currency)}`}</span>
      {limit !== null && <Meter part={limit ? used / limit : 1} />}
      {limit !== null && <button type="button" className="link small" onClick={() => { onOpen?.(); showRequest() }}>{request?.state === 'waiting' ? 'View my request' : 'Request more'}</button>}
    </span>
  )
}

export function AiRequestDialog() {
  const { open } = useDialog()
  const month = useAiState()?.month
  return <Dialog title="Additional AI budget" className="team-dialog ai-request" open={open} onClose={close}>{month && month.limit !== null && <Content key={month.request?.state} month={month} limit={month.limit} />}</Dialog>
}

function Content({ month, limit }: { month: Month; limit: number }) {
  const client = useQueryClient()
  const { currency, used, left, request } = month
  const name = monthName(new Date().toISOString().slice(0, 10))
  const [amount, setAmount] = useState('')
  const [reason, setReason] = useState('')
  const entered = readAmount(amount)
  const keep = (now: AiState) => client.setQueryData(['ai'], now)
  const send = useMutation({ mutationFn: () => api.askForMoreAi(entered!, reason), onSuccess: keep })
  const withdraw = useMutation({ mutationFn: api.withdrawMoreAi, onSuccess: keep })
  const ready = !!entered && entered > 0 && !!reason.trim()
  const submit = (e: FormEvent) => { e.preventDefault(); if (ready && !send.isPending) send.mutate() }
  const error = send.error ?? withdraw.error
  return (
    <div className="team-window">
      <section className="budget">
        <span>Used in {name}</span><b>{formatMoney(used, currency)} of {formatMoney(limit, currency)}</b>
        <Meter part={limit ? used / limit : 1} />
        {left !== null && <><span className="muted small">Remaining budget of your team</span><span className="muted small">{formatMoney(Math.max(0, left), currency)}</span></>}
      </section>
      {request?.state === 'waiting' ? (
        <>
          <p role="status">Your request for <b>{formatMoney(request.amount, currency)}</b> is under review by the managers of your team. You will be notified of the decision.</p>
          {error && <Notice tone="error">{error.message}</Notice>}
          <footer><button type="button" disabled={withdraw.isPending} onClick={() => withdraw.mutate()}>Withdraw request</button></footer>
        </>
      ) : (
        <form onSubmit={submit}>
          {request?.state === 'declined' && <Notice tone="warning">Your request for {formatMoney(request.amount, currency)} was declined.{request.answer && ` Reason: ${request.answer}`}</Notice>}
          <label>Additional amount for {name}, in {currency}<input type="number" min="0.01" step="0.01" required value={amount} placeholder="For example, 50" onChange={(e) => setAmount(e.target.value)} /></label>
          <label>Reason<textarea required rows={2} maxLength={1000} placeholder="For example, the analysis you are working on" value={reason} onChange={(e) => setReason(e.target.value)} /></label>
          {error && <Notice tone="error">{error.message}</Notice>}
          <footer><span className="muted small">The managers of your team will review your request. It applies to this month only.</span><button type="submit" className="primary" disabled={!ready || send.isPending}>Send request</button></footer>
        </form>
      )}
    </div>
  )
}
