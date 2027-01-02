import { useMutation, useQueryClient } from '@tanstack/react-query'
import { type FormEvent, useState } from 'react'
import { api } from '../../api/client'
import type { ModelPrice, Prices } from '../../api/types'
import { amountText, readAmount } from '../../shared/money'
import { Dialog, Icon, IconButton, Notice, Spinner } from '../../shared/ui'
import { ModelTable, PriceTable, usePrices } from '../teams/PriceList'
import { date } from '../teams/teams'
import { AdminFrame } from './AdminFrame'

const GB = 1e9

/** For administrators: what the teams pay. */
export function PricesPage() {
  const { data, error } = usePrices()
  const [list, setList] = useState(false)
  const [model, setModel] = useState<ModelPrice | 'new' | null>(null)
  return (
    <AdminFrame page="prices" tools={(
      <>
        <span className="spacer" />
        {data?.now && <span className="muted">In {data.currency}. Valid since {date(data.now.month)}</span>}
        {data && <button type="button" className="primary" onClick={() => setList(true)}><Icon name="edit" /> {data.next ? 'Change' : 'Set'} prices from {date(data.next_month)}</button>}
      </>
    )}>
      {error && <Notice tone="error">{error.message}</Notice>}
      {data ? <Content prices={data} edit={setModel} /> : !error && <Spinner label="Loading" />}
      <Dialog title={`Prices from ${data ? date(data.next_month) : ''}`} className="team-dialog" open={list} onClose={() => setList(false)}>{data && <ListForm prices={data} done={() => setList(false)} />}</Dialog>
      <Dialog title={model === 'new' ? 'Add AI model' : 'AI model'} className="team-dialog" open={model !== null} onClose={() => setModel(null)}>{data && model && <ModelForm prices={data} model={model === 'new' ? null : model} done={() => setModel(null)} />}</Dialog>
    </AdminFrame>
  )
}

function useChange(done?: () => void) {
  const client = useQueryClient()
  return useMutation({
    mutationFn: (f: () => Promise<Prices>) => f(),
    onSuccess: (now) => { client.setQueryData(['prices'], now); for (const key of ['costs', 'ai', 'team', 'notifications']) void client.invalidateQueries({ queryKey: [key] }); done?.() },
  })
}

function Content({ prices, edit }: { prices: Prices; edit: (model: ModelPrice | 'new') => void }) {
  const act = useChange()
  const { now, next, unpriced } = prices
  return (
    <>
      {act.error && <Notice tone="error">{act.error.message}</Notice>}
      {!prices.active && <section className="card"><h3>Meadas does not bill anything at present</h3><p className="muted">Set prices to bill subscriptions, storage and the AI to the cost centers of the teams. Prices always take effect on the first day of a month, and all managers are notified in advance. Prices for AI models take effect immediately.</p></section>}
      {unpriced && <Notice tone="warning">The model {unpriced} has no price. The Meadas token cannot be used until you set one.</Notice>}
      {now && <section><div className="files-head"><h3>Current prices</h3></div><PriceTable prices={prices} list={now} /></section>}
      {next && (
        <section>
          <div className="files-head"><h3>Prices from {date(next.month)}</h3><span className="muted">The managers of all teams have been notified</span><span className="spacer" /><button type="button" disabled={act.isPending} onClick={() => act.mutate(api.dropPrices)}>Withdraw</button></div>
          <PriceTable prices={prices} list={next} />
        </section>
      )}
      <section>
        <div className="files-head"><h3>AI models</h3><span className="muted">Price per 1 million tokens, only with the Meadas token</span><span className="spacer" /><button type="button" onClick={() => edit('new')}><Icon name="plus" /> Add model</button></div>
        <ModelTable prices={prices} actions={(x) => (
          <><button type="button" aria-label={`Change the price of ${x.model}`} onClick={() => edit(x)}>Change</button><IconButton icon="trash" label={`Delete the price of ${x.model}`} disabled={act.isPending} onClick={() => { if (confirm(`Delete the price of ${x.model}? This model can then not be used with the Meadas token.`)) act.mutate(() => api.dropModelPrice(x.model)) }} /></>
        )} />
      </section>
    </>
  )
}

const Amount = ({ label, value, set }: { label: string; value: string; set: (to: string) => void }) => <label>{label}<input type="number" min={0} step="any" required value={value} onChange={(e) => set(e.target.value)} /></label>
const valid = (x: number | null | undefined): x is number => typeof x === 'number' && x >= 0

function ListForm({ prices, done }: { prices: Prices; done: () => void }) {
  const before = prices.next ?? prices.now
  const [person, setPerson] = useState(amountText(before?.person ?? null)), [gb, setGb] = useState(before ? String(before.person_bytes / GB) : ''), [storage, setStorage] = useState(amountText(before?.storage ?? null))
  const save = useChange(done)
  const [a, b, c] = [readAmount(person), readAmount(gb), readAmount(storage)]
  const ready = valid(a) && valid(b) && valid(c)
  const submit = (e: FormEvent) => { e.preventDefault(); if (ready && !save.isPending) save.mutate(() => api.setPrices({ person: a, person_bytes: Math.round(Number(gb) * GB), storage: c })) }
  return (
    <form className="team-window" onSubmit={submit}>
      <div className="pair even">
        <Amount label={`Subscription per person and month, in ${prices.currency}`} value={person} set={setPerson} />
        <Amount label="Storage included per person, in GB" value={gb} set={setGb} />
      </div>
      <Amount label={`Additional storage per GB and month, in ${prices.currency}`} value={storage} set={setStorage} />
      {save.error && <Notice tone="error">{save.error.message}</Notice>}
      <footer><span className="muted small">The managers of all teams are notified. You can change or withdraw these prices until they take effect.</span><button type="submit" className="primary" disabled={!ready || save.isPending}>Save and notify</button></footer>
    </form>
  )
}

function ModelForm({ prices, model, done }: { prices: Prices; model: ModelPrice | null; done: () => void }) {
  const [name, setName] = useState(model?.model ?? prices.unpriced ?? ''), [sent, setSent] = useState(amountText(model?.sent ?? null)), [received, setReceived] = useState(amountText(model?.received ?? null))
  const save = useChange(done)
  const [a, b] = [readAmount(sent), readAmount(received)]
  const ready = !!name.trim() && valid(a) && valid(b)
  const submit = (e: FormEvent) => { e.preventDefault(); if (ready && !save.isPending) save.mutate(() => api.setModelPrice({ model: name.trim(), sent: a, received: b })) }
  return (
    <form className="team-window" onSubmit={submit}>
      <label>Model<input required maxLength={200} readOnly={!!model} spellCheck={false} placeholder="Exactly as in the settings of the server" value={name} onChange={(e) => setName(e.target.value)} /></label>
      <div className="pair even">
        <Amount label={`1 million tokens sent, in ${prices.currency}`} value={sent} set={setSent} />
        <Amount label={`1 million tokens received, in ${prices.currency}`} value={received} set={setReceived} />
      </div>
      {save.error && <Notice tone="error">{save.error.message}</Notice>}
      <footer><span className="muted small">The price takes effect immediately, for all new questions.</span><button type="submit" className="primary" disabled={!ready || save.isPending}>Save</button></footer>
    </form>
  )
}
