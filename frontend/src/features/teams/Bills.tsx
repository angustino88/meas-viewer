import { useMutation } from '@tanstack/react-query'
import { type FormEvent, type ReactNode, useState } from 'react'
import { api } from '../../api/client'
import type { Bill, Team } from '../../api/types'
import { formatMoney, monthName } from '../../shared/money'
import { Dialog, Icon, Notice } from '../../shared/ui'
import { save } from '../admin/save'
import { CostLines } from './Costs'
import { useRefreshTeams } from './state'
import { billName, billState, billTable, date } from './teams'

export const saveBills = (name: string, bills: Bill[], currency: string) => save(name, billTable(bills, currency))

/** One row for each month, or for each team */
export function BillTable({ bills, currency, by, onOpen }: { bills: Bill[]; currency: string; by: 'month' | 'team'; onOpen: (x: Bill) => void }) {
  return (
    <table className="report-table">
      <thead><tr><th>{by === 'month' ? 'Month' : 'Team'}</th><th>Cost center</th><th>Status</th><th className="right">Total</th><th><span className="sr-only">Actions</span></th></tr></thead>
      <tbody>
        {bills.map((x) => (
          <tr key={x.id}>
            <td><b>{by === 'month' ? monthName(x.month) : x.name}</b></td><td>{x.cost_center}</td><td>{billState(x)}</td><td className="right">{formatMoney(x.total, currency)}</td>
            <td className="actions"><button type="button" aria-label={`View the bill ${by === 'month' ? `for ${monthName(x.month)}` : `of ${x.name}`}`} onClick={() => onOpen(x)}>View</button></td>
          </tr>
        ))}
      </tbody>
    </table>
  )
}

/** The bills of a team, for its managers */
export function Bills({ team }: { team: Team }) {
  const [open, setOpen] = useState<string | null>(null)
  const bill = team.bills.find((x) => x.id === open)
  return (
    <section>
      <div className="files-head">
        <h3>Bills</h3><span className="spacer" />
        <button type="button" onClick={() => saveBills(`bills_${team.name}`, team.bills, team.currency)}><Icon name="download" /> Save as CSV</button>
      </div>
      <BillTable bills={team.bills} currency={team.currency} by="month" onOpen={(x) => setOpen(x.id)} />
      <BillDialog bill={bill} currency={team.currency} onClose={() => setOpen(null)}>{bill && team.manages && <Object key={bill.id} team={team} bill={bill} />}</BillDialog>
    </section>
  )
}

/** A bill with its objections. `children`: what this person can do */
export function BillDialog({ bill, currency, onClose, children }: { bill: Bill | undefined; currency: string; onClose: () => void; children: ReactNode }) {
  return (
    <Dialog title={bill ? billName(bill) : 'Bill'} className="team-dialog" open={!!bill} onClose={onClose}>
      {bill && (
        <div className="team-window">
          <div className="files-head">
            <span><b>{bill.name}</b>, cost center <b>{bill.cost_center}</b><br /><span className="muted small">Issued on {date(bill.created_at)}. {billState(bill)}{bill.charged_by && ` by ${bill.charged_by}`}</span></span>
            <span className="spacer" />
            <button type="button" onClick={() => saveBills(`bill_${bill.month.slice(0, 7)}_${bill.name}`, [bill], currency)}><Icon name="download" /> Save as CSV</button>
          </div>
          <section className="card"><CostLines lines={bill.lines} total={bill.total} currency={currency} /></section>
          {bill.objections.length > 0 && (
            <section>
              <h3>Objections</h3>
              {bill.objections.map((x) => (
                <div key={x.at} className="objection">
                  <span><b>{x.by}</b> <span className="muted small">{date(x.at)}</span></span><blockquote>{x.text}</blockquote>
                  {x.answered_at ? <><span><b>{x.answered_by}</b> <span className="muted small">{date(x.answered_at)}</span></span><blockquote>{x.answer}</blockquote></> : <span className="muted small">Awaiting a response from the administrators</span>}
                </div>
              ))}
            </section>
          )}
          {children}
        </div>
      )}
    </Dialog>
  )
}

function Object({ team, bill }: { team: Team; bill: Bill }) {
  const refresh = useRefreshTeams()
  const [text, setText] = useState('')
  const send = useMutation({ mutationFn: () => api.objectTo(team.id, bill.id, text), onSuccess: () => { setText(''); return refresh() } })
  if (!bill.can_object) return null
  const submit = (e: FormEvent) => { e.preventDefault(); if (text.trim() && !send.isPending) send.mutate() }
  return (
    <form onSubmit={submit}>
      <label>Objection<textarea required rows={2} maxLength={2000} placeholder="Describe which item is incorrect, and why" value={text} onChange={(e) => setText(e.target.value)} /></label>
      {send.error && <Notice tone="error">{send.error.message}</Notice>}
      <footer><span className="muted small">Possible until {date(bill.object_until)}. The bill is not charged before the administrators have responded.</span><button type="submit" disabled={!text.trim() || send.isPending}>Submit objection</button></footer>
    </form>
  )
}
