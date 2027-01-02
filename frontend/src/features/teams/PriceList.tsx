import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { api } from '../../api/client'
import type { Prices } from '../../api/types'
import { formatMoney, formatPrice } from '../../shared/money'
import { Dialog, Notice, Spinner } from '../../shared/ui'
import { date, space } from './teams'

export const usePrices = (enabled = true) => useQuery({ queryKey: ['prices'], queryFn: api.prices, enabled, staleTime: 60_000 })

/** What everything costs, and how it is counted */
export function PriceTable({ prices, list }: { prices: Prices; list: NonNullable<Prices['now']> }) {
  const { currency } = prices
  return (
    <table className="report-table prices">
      <thead><tr><th>Item</th><th className="right">Price</th><th>Calculation</th></tr></thead>
      <tbody>
        <tr><td><b>Subscription</b></td><td className="right">{formatPrice(list.person, currency)} per person and month</td><td>For each person who is in the team during the month. Includes {space(list.person_bytes)} of storage for the team</td></tr>
        <tr><td><b>Additional storage</b></td><td className="right">{formatPrice(list.storage, currency)} per GB and month</td><td>The highest usage of the month, above the included storage</td></tr>
        <tr><td><b>AI with the Meadas token</b></td><td className="right">Depends on the model</td><td>Each question, at the price that applies at that time. Personal tokens and team tokens are not billed</td></tr>
        <tr><td><b>Services</b></td><td className="right">Individual offer</td><td>Only after a manager of the team has approved the service</td></tr>
      </tbody>
    </table>
  )
}

export function ModelTable({ prices, actions }: { prices: Prices; actions?: (model: Prices['models'][number]) => React.ReactNode }) {
  const { currency, models } = prices
  return (
    <table className="report-table prices">
      <thead><tr><th>Model</th><th className="right">Tokens sent</th><th className="right">Tokens received</th>{actions && <th><span className="sr-only">Actions</span></th>}</tr></thead>
      <tbody>
        {models.map((x) => <tr key={x.model}><td><b>{x.model}</b></td><td className="right">{formatPrice(x.sent, currency)}</td><td className="right">{formatPrice(x.received, currency)}</td>{actions && <td className="actions">{actions(x)}</td>}</tr>)}
        {!models.length && <tr><td colSpan={4} className="empty">No prices for AI models yet.</td></tr>}
      </tbody>
    </table>
  )
}

/** For everybody: what a team costs. Nothing, as long as there are no prices. */
export function PriceLink({ text = 'Price list' }: { text?: string }) {
  const [open, setOpen] = useState(false)
  const { data, error } = usePrices()
  if (!data?.active) return null
  const list = data.now ?? data.next
  return (
    <>
      <button type="button" className="link" onClick={() => setOpen(true)}>{text}</button>
      <Dialog title="Price list" className="price-dialog" open={open} onClose={() => setOpen(false)}>
        {error && <Notice tone="error">{error.message}</Notice>}
        {!list ? <Spinner label="Loading" /> : (
          <div className="team-window">
            <p>{data.now ? `Valid since ${date(list.month)}.` : `Valid from ${date(list.month)}.`}{data.now && data.next && ` New prices apply from ${date(data.next.month)}.`}</p>
            <PriceTable prices={data} list={list} />
            {data.now && data.next && <><h3>From {date(data.next.month)}</h3><PriceTable prices={data} list={data.next} /></>}
            <section><h3>AI models</h3><p className="muted small">Price per 1 million tokens, only with the Meadas token</p><ModelTable prices={data} /></section>
          </div>
        )}
      </Dialog>
    </>
  )
}

/** Before somebody gets or creates a team */
export function PriceNote() {
  const { data } = usePrices()
  const list = data?.now ?? data?.next
  if (!data?.active || !list) return null
  return <p className="muted small">A team costs {formatMoney(list.person, data.currency)} per person and month, including {space(list.person_bytes)} of storage. It is billed monthly to the cost center of the team. <PriceLink text="View the price list" /></p>
}
