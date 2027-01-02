import { useMutation, useQueries, useQuery } from '@tanstack/react-query'
import { type FormEvent, useState } from 'react'
import { api } from '../../api/client'
import type { AllCosts, Bill, TeamCostRow } from '../../api/types'
import { formatCount } from '../../shared/format'
import { formatMoney, monthName, readAmount } from '../../shared/money'
import { Dialog, Icon, Meter, Notice, Spinner, Tile } from '../../shared/ui'
import { TOKENS } from '../account/tokens'
import { BillDialog, BillTable } from '../teams/Bills'
import { usePrices } from '../teams/PriceList'
import { teamAddress, useRefreshTeams } from '../teams/state'
import { billTable, date, PARTS } from '../teams/teams'
import { AdminFrame, NewTeams } from './AdminFrame'
import { Pager, usePages } from './Pager'
import { save } from './save'

const LATEST = 3 // months whose bills can still be open

/** For administrators: what the teams owe, and the bills. */
export function CostsPage() {
  const costs = useQuery({ queryKey: ['costs'], queryFn: api.costs, refetchInterval: 60_000, staleTime: 0 })
  const [service, setService] = useState(false)
  return (
    <AdminFrame page="costs" tools={costs.data && (
      <>
        <span className="spacer" />
        <button type="button" disabled={!costs.data.teams.length} onClick={() => setService(true)}><Icon name="plus" /> Add service or credit</button>
      </>
    )}>
      <NewTeams />
      {costs.error && <Notice tone="error">{costs.error.message}</Notice>}
      {costs.data ? <Content costs={costs.data} /> : !costs.error && <Spinner label="Loading" />}
      <Dialog title="Add service or credit" className="team-dialog" open={service} onClose={() => setService(false)}>{costs.data && <ServiceForm costs={costs.data} done={() => setService(false)} />}</Dialog>
    </AdminFrame>
  )
}

const useBillsOf = (months: string[]) => useQueries({ queries: months.map((month) => ({ queryKey: ['bills', month], queryFn: () => api.billsOf(month), staleTime: 0 })) })

function Content({ costs }: { costs: AllCosts }) {
  const { currency, teams, billed } = costs
  const [month, setMonth] = useState(billed[0] ?? '')
  const [open, setOpen] = useState<string | null>(null)
  const latest = useBillsOf([...new Set([...billed.slice(0, LATEST), month].filter(Boolean))])
  const all = latest.flatMap((x) => x.data ?? [])
  const shown = all.filter((x) => x.month === month)
  const bill = all.find((x) => x.id === open)
  const prices = usePrices().data
  const sum = (part: keyof TeamCostRow['costs']) => formatMoney(teams.reduce((n, x) => n + x.costs[part], 0), currency)
  const total = teams.reduce((n, x) => n + x.total, 0)
  const people = teams.reduce((n, x) => n + x.people, 0)
  const pages = usePages(teams, '')
  const charged = shown.filter((x) => x.state === 'charged')
  return (
    <>
      <ToDo costs={costs} bills={all} onOpen={(x) => setOpen(x.id)} />
      {prices && !prices.active && <section className="card"><h3>Meadas does not bill anything at present</h3><p className="muted">Bills are issued once <a href="#/admin/prices">prices</a> are set. You can already offer services.</p></section>}
      <div className="tiles">
        <Tile label="Subscriptions" value={sum('people')} about={`${formatCount(people)} ${people === 1 ? 'person' : 'people'} in ${formatCount(teams.length)} team${teams.length === 1 ? '' : 's'}`} />
        <Tile label="AI" value={sum('ai')} about="Questions with the Meadas token" />
        <Tile label="Storage" value={sum('storage')} about="Above the included storage" />
        <Tile label="Services" value={sum('service')} about="Approved by the managers, and credits" />
      </div>
      <section>
        <div className="files-head"><h3>{monthName(costs.month)}, to date</h3><span className="muted">{formatMoney(total, currency)} in total</span></div>
        <table className="report-table">
          <thead><tr><th>Team</th><th className="right">People</th><th className="right">{PARTS.people}</th><th className="right">{PARTS.ai}</th><th className="right">{PARTS.storage}</th><th className="right">{PARTS.service}</th><th className="right">Total</th><th>Monthly limit</th><th><span className="sr-only">Actions</span></th></tr></thead>
          <tbody>
            {pages.shown.map((x) => (
              <tr key={x.id}>
                <td className="full-name"><b>{x.name}</b><div className="muted small">Cost center {x.cost_center}</div></td>
                <td className="right">{formatCount(x.people)}</td><td className="right">{formatMoney(x.costs.people, currency)}</td>
                <td className="right">{x.used === 'server' || x.costs.ai ? formatMoney(x.costs.ai, currency) : <span className="muted">{x.used === 'own' ? 'Personal tokens' : TOKENS.team}</span>}</td>
                <td className="right">{formatMoney(x.costs.storage, currency)}</td><td className="right">{formatMoney(x.costs.service, currency)}</td><td className="right"><b>{formatMoney(x.total, currency)}</b></td>
                <td>{x.most === null ? <span className="muted">No limit</span> : <><Meter part={x.most ? x.total / x.most : 1} warn={0.8} /> <span className="muted">{formatMoney(x.most, currency)}</span></>}</td>
                <td className="actions"><a className="button" href={teamAddress(x.id)} aria-label={`Open the team ${x.name}`}>Open</a></td>
              </tr>
            ))}
            {!teams.length && <tr><td colSpan={9} className="empty">No teams yet.</td></tr>}
          </tbody>
        </table>
        <Pager {...pages} what="teams" />
      </section>
      {billed.length > 0 && (
        <section>
          <div className="files-head">
            <h3>Bills</h3>
            <label className="inline">Month<select value={month} onChange={(e) => setMonth(e.target.value)}>{billed.map((x) => <option key={x} value={x}>{monthName(x)}</option>)}</select></label>
            <span className="muted">{shown.length} bill{shown.length === 1 ? '' : 's'}, {formatMoney(shown.reduce((n, x) => n + x.total, 0), currency)}</span>
            <span className="spacer" />
            <button type="button" disabled={!charged.length} title={charged.length ? 'All charged bills of this month, one line for each item' : 'Charge the bills first'} onClick={() => save(`finance_${month.slice(0, 7)}`, billTable(charged, currency))}><Icon name="download" /> Export for finance (CSV)</button>
          </div>
          <BillTable bills={shown} currency={currency} by="team" onOpen={(x) => setOpen(x.id)} />
        </section>
      )}
      <BillDialog bill={bill} currency={currency} onClose={() => setOpen(null)}>{bill?.state === 'open' && <Correction key={`${bill.id} ${bill.objections.length}`} bill={bill} currency={currency} />}</BillDialog>
    </>
  )
}

/** What waits for the administrators, and services that wait for a manager */
function ToDo({ costs, bills, onOpen }: { costs: AllCosts; bills: Bill[]; onOpen: (x: Bill) => void }) {
  const act = useMutation({ mutationFn: (f: () => Promise<void>) => f(), onSettled: useRefreshTeams() })
  const { currency } = costs
  const objections = bills.filter((x) => x.state === 'open' && x.objections.some((o) => !o.answered_at))
  const ready = costs.billed.flatMap((month) => { const rows = bills.filter((x) => x.month === month && x.can_charge); return rows.length ? [{ month, rows }] : [] })
  if (!objections.length && !ready.length && !costs.services.length && !act.error) return null
  return (
    <section className="card asking" aria-label="Pending tasks">
      <h3>Pending tasks</h3>
      {act.error && <Notice tone="error">{act.error.message}</Notice>}
      <ul>
        {objections.map((x) => (
          <li key={x.id}><div><Icon name="comment" /><b>{x.name} objects to the bill for {monthName(x.month)}</b><span className="muted small">{formatMoney(x.total, currency)}</span><span className="spacer" /><button type="button" className="primary" aria-label={`Respond to ${x.name}`} onClick={() => onOpen(x)}>Respond</button></div><blockquote>{x.objections.find((o) => !o.answered_at)?.text}</blockquote></li>
        ))}
        {ready.map(({ month, rows }) => {
          const total = formatMoney(rows.reduce((n, x) => n + x.total, 0), currency), what = `${rows.length} bill${rows.length === 1 ? '' : 's'}`
          return <li key={month}><div><Icon name="file" /><b>The bills for {monthName(month)} are ready to be charged</b><span className="muted small">{what}, {total}</span><span className="spacer" /><button type="button" className="primary" disabled={act.isPending} onClick={() => { if (confirm(`Charge ${what} for ${monthName(month)}, ${total} in total? Charged bills can no longer be changed.`)) act.mutate(() => api.chargeBills(month)) }}>Charge {monthName(month, false)}</button></div></li>
        })}
        {costs.services.map((x) => (
          <li key={x.id}><div><Icon name="ticket" /><b>{x.text}</b><span className="muted small">{formatMoney(x.amount, currency)} for {x.team}, {date(x.created_at)}. Awaiting approval by a manager</span><span className="spacer" /><button type="button" aria-label={`Withdraw the service ${x.text}`} disabled={act.isPending} onClick={() => act.mutate(() => api.withdrawService(x.team_id, x.id))}>Withdraw</button></div></li>
        ))}
      </ul>
    </section>
  )
}

/** The answer to an objection, and a line that corrects the bill, or only one of them */
function Correction({ bill, currency }: { bill: Bill; currency: string }) {
  const refresh = useRefreshTeams()
  const objection = bill.objections.find((x) => !x.answered_at)
  const [answer, setAnswer] = useState(''), [text, setText] = useState(''), [amount, setAmount] = useState('')
  const entered = readAmount(amount)
  const corrects = !!entered && !!text.trim()
  const save = useMutation({
    mutationFn: () => (objection ? api.answerObjection(bill.id, answer, text, entered ?? 0) : api.correctBill(bill.id, text, entered!)),
    onSuccess: () => { setAnswer(''); setText(''); setAmount(''); return refresh() },
  })
  const ready = objection ? !!answer.trim() && (corrects || (!entered && !text.trim())) : corrects
  const submit = (e: FormEvent) => { e.preventDefault(); if (ready && !save.isPending) save.mutate() }
  return (
    <form onSubmit={submit}>
      <h3>{objection ? `Respond to ${objection.by}` : 'Add correction'}</h3>
      {objection && <label>Response<textarea required rows={2} maxLength={2000} value={answer} onChange={(e) => setAnswer(e.target.value)} /></label>}
      <div className="pair">
        <label>{objection ? 'Correction (optional)' : 'Description'}<input maxLength={300} placeholder="Shown as an additional line of the bill" value={text} onChange={(e) => setText(e.target.value)} /></label>
        <label>Amount in {currency}<input type="number" step="0.01" placeholder="For example, -12.50" value={amount} onChange={(e) => setAmount(e.target.value)} /></label>
      </div>
      {save.error && <Notice tone="error">{save.error.message}</Notice>}
      <footer><span className="muted small">The managers of {bill.name} are notified.</span><button type="submit" className="primary" disabled={!ready || save.isPending}>{objection ? 'Send response' : 'Add correction'}</button></footer>
    </form>
  )
}

/** A service waits for a manager. A credit counts at once. */
function ServiceForm({ costs, done }: { costs: AllCosts; done: () => void }) {
  const refresh = useRefreshTeams()
  const [kind, setKind] = useState<'service' | 'credit'>('service')
  const [team, setTeam] = useState(costs.teams[0]?.id ?? ''), [text, setText] = useState(''), [amount, setAmount] = useState(''), [feedback, setFeedback] = useState('')
  const entered = readAmount(amount)
  const ready = !!team && !!text.trim() && !!entered && entered > 0
  const save = useMutation({ mutationFn: () => api.offerService(team, { text, amount: kind === 'credit' ? -entered! : entered!, feedback: feedback ? Number(feedback) : null }), onSuccess: async () => { await refresh(); done() } })
  const submit = (e: FormEvent) => { e.preventDefault(); if (ready && !save.isPending) save.mutate() }
  return (
    <form className="team-window" onSubmit={submit}>
      <div className="segmented" role="group" aria-label="Type">{(['service', 'credit'] as const).map((x) => <button key={x} type="button" aria-pressed={kind === x} onClick={() => setKind(x)}>{x === 'service' ? 'Service' : 'Credit'}</button>)}</div>
      <label>Team<select value={team} onChange={(e) => setTeam(e.target.value)}>{costs.teams.map((x) => <option key={x.id} value={x.id}>{x.name} ({x.cost_center})</option>)}</select></label>
      <label>Description<input required maxLength={300} placeholder={kind === 'service' ? 'For example, import of 300 recordings' : 'For example, compensation for an outage'} value={text} onChange={(e) => setText(e.target.value)} /></label>
      <div className="pair even">
        <label>Amount in {costs.currency}<input type="number" min="0.01" step="0.01" required value={amount} onChange={(e) => setAmount(e.target.value)} /></label>
        <label>Feedback number (optional)<input type="number" min={1} step={1} placeholder="For example, 48" value={feedback} onChange={(e) => setFeedback(e.target.value)} /></label>
      </div>
      {save.error && <Notice tone="error">{save.error.message}</Notice>}
      <footer><span className="muted small">{kind === 'service' ? 'A manager of the team must approve the service. It is then added to the bill of that month.' : 'The credit is deducted from the bill of this month immediately.'}</span><button type="submit" className="primary" disabled={!ready || save.isPending}>{kind === 'service' ? 'Send to the managers' : 'Add credit'}</button></footer>
    </form>
  )
}
