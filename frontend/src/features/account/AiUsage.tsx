import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { create } from 'zustand'
import { api } from '../../api/client'
import type { AiState } from '../../api/types'
import { formatCount } from '../../shared/format'
import { Dialog, Empty, Notice } from '../../shared/ui'
import { DayChart } from '../admin/charts'
import { calendar, formatDay, tokensOf, totalOf, USES } from '../admin/report'
import { inLastDays, usedText } from './tokens'

const useDialog = create<{ open: boolean }>()(() => ({ open: false }))
const PERIODS = [30, 90, 365]

/** Read again each time that it is opened, because every question changes it. */
const useOwnUsage = (days: number) => useQuery({ queryKey: ['ai-usage', days], queryFn: () => api.aiUsage(days), refetchOnMount: 'always' })

/** What personal tokens have used, in short. Also when it is not chosen or already deleted: every sign-out does that, but the bill stays. */
export function OwnTokens({ state, onOpen }: { state: AiState; onOpen?: () => void }) {
  const { data } = useOwnUsage(30)
  if (!data || !((state.own && state.uses === 'own') || data.since)) return null
  return (
    <div className="own-tokens">
      <span>Personal token, today</span><b>{usedText(inLastDays(data.history, 1))}</b>
      <span>In the last 30 days</span><b>{usedText(totalOf(data.history))}</b>
      <button type="button" className="link" onClick={() => { onOpen?.(); useDialog.setState({ open: true }) }}>Show the token usage</button>
    </div>
  )
}

export function AiUsageDialog() {
  const { open } = useDialog()
  return <Dialog title="Token usage" className="ai-usage-dialog" open={open} onClose={() => useDialog.setState({ open: false })}><Content /></Dialog>
}

function Content() {
  const [days, setDays] = useState(30)
  const { data, error } = useOwnUsage(days)
  if (error) return <Notice tone="error">{error.message}</Notice>
  if (!data) return <p className="empty">Loading…</p>
  if (!data.since) return <Empty icon="spark">You have not asked the AI with a personal token yet. After your first question, you see here how many tokens it has used.</Empty>
  const all = totalOf(data.history)
  const known = !all.questions || tokensOf(all) > 0
  const what = known ? 'Tokens' : 'Requests'
  return (
    <div className="ai-usage">
      <p>Usage of your personal tokens by your questions, across all browsers. Questions that use the team token or the Meadas token are not included.</p>
      <div className="usage-tiles">
        {[1, 7, days].map((n) => {
          const x = inLastDays(data.history, n)
          return (
            <section key={n} className="card tile">
              <h3>{n === 1 ? 'Today' : `Last ${n} days`}</h3>
              <b>{formatCount(known ? tokensOf(x) : x.questions)}</b>
              <span className="muted small">{known ? `tokens in ${formatCount(x.questions)} ${x.questions === 1 ? 'request' : 'requests'}` : 'requests'}</span>
            </section>
          )
        })}
      </div>
      {all.uncounted > 0 && <Notice tone="warning">The AI provider did not report the tokens of {formatCount(all.uncounted)} requests, so {known ? 'the actual usage is higher' : 'only the requests are shown'}.</Notice>}
      <section>
        <header>
          <h3>{what} per day</h3>
          <div className="segmented" role="group" aria-label="Time">
            {PERIODS.map((n) => <button key={n} type="button" aria-pressed={days === n} onClick={() => setDays(n)}>{n} days</button>)}
          </div>
        </header>
        <DayChart points={calendar(data)} kind="columns" label={`${what} per day with a personal token`} value={(p) => (p.row ? (known ? tokensOf(p.row) : p.row.questions) : 0)}
          about={(p) => (known ? `tokens in ${formatCount(p.row?.questions ?? 0)} requests` : 'requests')} />
      </section>
      {data.uses.length > 0 && (
        <div className="usage-table">
          <table className="report-table">
            <thead><tr><th>Used for</th><th>Model</th><th className="right">Requests</th><th className="right">Tokens sent</th><th className="right">Tokens received</th></tr></thead>
            <tbody>
              {data.uses.map((x) => (
                <tr key={`${x.kind} ${x.model}`}><td>{USES[x.kind]}</td><td className="model">{x.model}</td><td className="right">{formatCount(x.questions)}</td><td className="right">{formatCount(x.prompt_tokens)}</td><td className="right">{formatCount(x.answer_tokens)}</td></tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <p className="muted small">Counted since {formatDay(data.since)}, as reported by the AI provider. Each day begins at 00:00 UTC. The assistant sends several requests per question. The figures of your AI provider are authoritative for billing.</p>
    </div>
  )
}
