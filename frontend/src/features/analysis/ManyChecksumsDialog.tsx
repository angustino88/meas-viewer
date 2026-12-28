import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useMemo, useState } from 'react'
import { api } from '../../api/client'
import type { Algorithm, BusHealth, ChecksumFit } from '../../api/types'
import { channelName, channelShort } from '../../shared/buses'
import { formatCount } from '../../shared/format'
import { Dialog, Icon, Notice, Spinner } from '../../shared/ui'
import { spaceOf } from '../spaces/spaces'
import { checksOf } from './bus'
import { useFor, withAlgorithm } from './checksum'
import { AlgorithmSelect, AUTOMATIC, FormulaField, type Names, NEW, ProtectedBytes, readByte, useTried, ValueFields } from './checksumFields'
import { chosenFor, fitsOf, keyFor, type ManyRow, type ManyStart, needsOf, type RowFit, rowsOf, valueFor, withMany, withoutMany } from './manyChecksums'

const NOTHING = '\t' // no algorithm is chosen yet
const MOST_USES = 1000 // as in backend/app/api/schemas.py
const AT_ONCE = 1000

/** One algorithm for the checksums of many messages. It is tried with each of them before it is applied. */
export function ManyChecksumsDialog({ start, onClose, bus, measurementId }: { start: ManyStart | 'empty' | null; onClose: () => void; bus: BusHealth; measurementId: string }) {
  return (
    <Dialog title="Apply an algorithm to checksums" open={!!start} onClose={onClose} className="checksum-dialog many-checksums">
      {start && <Loaded start={start === 'empty' ? null : start} bus={bus} measurementId={measurementId} done={onClose} />}
    </Dialog>
  )
}

interface Props { start: ManyStart | null; bus: BusHealth; measurementId: string; done: () => void }

function Loaded(props: Props) {
  const workspace = spaceOf(props.measurementId)
  const names = useQuery({ queryKey: ['check-names', workspace], queryFn: () => api.checkNames(workspace), staleTime: 0, gcTime: 0 })
  if (names.error) return <Notice tone="error">{names.error.message}</Notice>
  return names.data ? <Form names={names.data} workspace={workspace} {...props} /> : <Spinner label="Loading" />
}

const messages = (n: number) => `${formatCount(n)} message${n === 1 ? '' : 's'}`
const SHOW = { all: 'All', open: 'Not OK now', fit: 'Those that fit', ticked: 'Selected' }

function Form({ start, bus, names, workspace, measurementId, done }: Props & { names: Names; workspace: string | null }) {
  const client = useQueryClient()
  const [chosen, setChosen] = useState(start?.algorithm ?? NOTHING)
  const [drafts, setDrafts] = useState<Record<string, Algorithm>>(start?.draft ? { [start.algorithm]: start.draft } : {}) // what the user has written
  const [values, setValues] = useState(start?.values ?? {})
  const [first, setFirst] = useState(start?.first ?? '')
  const [last, setLast] = useState(start?.last ?? '')
  const [ticked, setTicked] = useState<ReadonlySet<string>>(new Set(start ? [keyFor(start.of.message, start.of.signal)] : []))
  const [search, setSearch] = useState('')
  const [show, setShow] = useState<keyof typeof SHOW>('all')

  const rows = useMemo(() => rowsOf(checksOf(bus)), [bus])
  const several = new Set(rows.flatMap((r) => r.channels)).size > 1
  const places = useMemo(() => rows.flatMap((r) => r.places), [rows])
  const own = names.algorithms.find((a) => a.name === chosen)
  const known = names.known.find((k) => k.name === chosen)
  const editable = chosen === NEW || !!own
  const { name, formula } = drafts[chosen] ?? own ?? known ?? { name: '', formula: '' }
  const written = !!formula.trim()

  const [tried, typing] = useTried({ formula, values, first: readByte(first), last: readByte(last) })
  const result = useQuery({
    queryKey: ['checksums', measurementId, places, tried],
    queryFn: async () => {
      const all: ChecksumFit[] = []
      for (let i = 0; i < places.length; i += AT_ONCE) all.push(...await api.tryChecksums(measurementId, { ...tried, places: places.slice(i, i + AT_ONCE) }))
      return all
    },
    enabled: !!tried.formula.trim() && places.length > 0,
    placeholderData: keepPreviousData,
    retry: false,
  })
  const waiting = written && (typing || result.isPlaceholderData || result.isFetching)
  const error = written && !waiting ? result.error : null
  const data = written && !error ? result.data : undefined
  const fits = useMemo(() => {
    const found = data && fitsOf(rows, data)
    return new Map(rows.map((r, i) => [r.key, found?.[i] ?? null]))
  }, [rows, data])
  const needs = needsOf(data)

  const text = search.trim().toLowerCase()
  const shown = rows.filter((r) => (!text || `${r.message}.${r.signal}`.toLowerCase().includes(text) || `${r.message} ${r.signal}`.toLowerCase().includes(text))
    && (show === 'all' || (show === 'open' ? r.state !== 'ok' : show === 'fit' ? !!fits.get(r.key)?.fits : ticked.has(r.key))))
  const selected = rows.filter((r) => ticked.has(r.key))
  const fitting = rows.filter((r) => fits.get(r.key)?.fits)
  const removable = chosen === AUTOMATIC ? selected.filter((r) => chosenFor(names.uses, r)) : []
  const unlike = data && !waiting ? selected.filter((r) => !fits.get(r.key)?.fits).length : 0
  const replaced = chosen !== AUTOMATIC && chosen !== NOTHING ? selected.filter((r) => r.state === 'ok').length : 0

  const save = useMutation({
    mutationFn: () => {
      const { algorithms, uses } = editable ? withAlgorithm(names, own ? own.name : null, { name: name.trim(), formula }) : names
      const needed = Object.fromEntries(Object.entries(values).filter(([x, value]) => value.trim() && needs.some((n) => n.name === x)))
      const next = chosen === AUTOMATIC ? withoutMany(uses, selected)
        : withMany(uses, selected, { algorithm: name.trim(), values: needed, first: readByte(first), last: readByte(last) })
      if (next.length > MOST_USES) throw new Error(`An algorithm can be chosen for ${formatCount(MOST_USES)} checksums. These would be ${formatCount(next.length)}.`)
      return api.saveCheckNames(workspace, { counters: names.counters, checksums: names.checksums, algorithms, uses: next })
    },
    onSuccess: () => {
      void client.invalidateQueries({ queryKey: ['bus'] }) // of every recording
      void client.invalidateQueries({ queryKey: ['frames'] }) // the trace can leave checksums out
      done()
    },
  })
  const count = chosen === AUTOMATIC ? removable.length : selected.length
  const ready = count > 0 && (chosen === AUTOMATIC || (written && !!name.trim() && !!data && !waiting))

  const change = <T,>(set: (value: T) => void) => (value: T) => { set(value); save.reset() }
  const write = (next: Partial<Algorithm>) => { setDrafts({ ...drafts, [chosen]: { name, formula, ...next } }); save.reset() }
  const copy = () => { setDrafts({ ...drafts, [NEW]: { name: '', formula } }); change(setChosen)(NEW) }
  const tick = (which: ManyRow[], on: boolean) => {
    const next = new Set(ticked)
    for (const { key } of which) { if (on) next.add(key); else next.delete(key) }
    change(setTicked)(next)
  }
  const all = shown.length > 0 && shown.every((r) => ticked.has(r.key))
  const some = shown.some((r) => ticked.has(r.key))
  const elsewhere = own ? names.uses.filter((u) => u.algorithm === own.name).length : 0
  const about = known ? known.about : chosen === NOTHING ? 'Choose a standard, or enter the algorithm of your customer.'
    : chosen === AUTOMATIC ? 'Removes your choice from the selected messages. The viewer then looks for their algorithm by itself again.'
      : chosen === NEW ? 'Write down how the checksum is calculated. The name is for finding it again.'
        : elsewhere ? `Already used for ${formatCount(elsewhere)} checksum${elsewhere > 1 ? 's' : ''}. A change holds for all of them.` : null

  if (!rows.length) return <p>This recording has no checksum that is known by its name. “Counter and CRC names” can change that.</p>
  return (
    <form onSubmit={(e) => e.preventDefault() /* Enter must not change many messages */}>
      <h3>1. Algorithm</h3>
      <div className="checksum-choice many-choice">
        <AlgorithmSelect names={names} value={chosen} onChange={change(setChosen)}>
          {chosen === NOTHING && <option value={NOTHING}>Choose …</option>}
          <option value={AUTOMATIC}>Automatic</option>
        </AlgorithmSelect>
        {editable && <label>Name<input value={name} maxLength={100} placeholder="Customer A, CRC-8" onChange={(e) => write({ name: e.target.value })} /></label>}
        {known && <button type="button" onClick={copy}>Change a copy</button>}
        {(editable || known) && <ProtectedBytes first={first} last={last} onFirst={change(setFirst)} onLast={change(setLast)} />}
      </div>
      {about && <p className="muted small">{about}</p>}
      {editable ? <FormulaField formula={formula} onChange={(formula) => write({ formula })} /> : written && <pre className="checksum-formula">{formula}</pre>}
      {error && <p className="error-text small" role="alert">{error.message}</p>}
      {needs.length > 0 && (
        <ValueFields title="Values for the messages" needs={needs} values={values} onChange={change(setValues)}>
          <p className="muted small">One value holds for every message. If each message has its own, paste two columns of a spreadsheet: message and number, one message per line.</p>
        </ValueFields>
      )}

      <h3>2. Messages</h3>
      <div className="many-tools">
        <label className="search"><Icon name="search" /><input type="search" placeholder="Message or signal" aria-label="Filter by message or signal" value={search} onChange={(e) => setSearch(e.target.value)} /></label>
        <select aria-label="Show" value={show} onChange={(e) => setShow(e.target.value as keyof typeof SHOW)}>{Object.entries(SHOW).map(([key, label]) => <option key={key} value={key}>{label}</option>)}</select>
        <button type="button" disabled={!fitting.length || waiting} title="Selects only the messages that this algorithm is right for" onClick={() => change(setTicked)(new Set(fitting.map((r) => r.key)))}>Select those that fit ({formatCount(fitting.length)})</button>
        {waiting && <Spinner label="Calculating" />}
      </div>
      <div className={`many-rows ${waiting ? 'stale' : ''}`}>
        <table className="data-table">
          <thead><tr>
            <th><input type="checkbox" aria-label="Select all" title={shown.length < rows.length ? 'All that are listed now' : 'All messages'} checked={all} ref={(box) => { if (box) box.indeterminate = some && !all }} disabled={!shown.length} onChange={(e) => tick(shown, e.target.checked)} /></th>
            <th>Message</th><th>Signal</th><th>Checked now as</th><th>With this algorithm</th>
          </tr></thead>
          <tbody>
            {shown.map((r) => {
              const rule = useFor(names.uses, r.message, r.signal)
              return (
                <tr key={r.key} className={ticked.has(r.key) ? 'active' : ''} onClick={(e) => { if (!(e.target instanceof HTMLInputElement)) tick([r], !ticked.has(r.key)) }}>
                  <td><input type="checkbox" aria-label={`${r.message}.${r.signal}`} checked={ticked.has(r.key)} onChange={(e) => tick([r], e.target.checked)} /></td>
                  <td title={`${r.message}, ${r.channels.map(channelName).join(', ')}`}>{r.message}{several && <span className="muted small"> {r.channels.map(channelShort).join(', ')}</span>}</td>
                  <td title={r.signal}>{r.signal}</td>
                  <td title={[r.how, r.result].filter(Boolean).join('\n')}><span className={r.state === 'ok' ? 'good' : r.state === 'wrong' ? 'error-text' : 'muted'}>{{ ok: 'OK', wrong: 'Wrong', lost: 'OK', unknown: 'Unknown' }[r.state]}</span>{rule ? `, ${rule.algorithm}` : r.how && `, ${r.how}`}</td>
                  <td>{chosen === AUTOMATIC ? <Chosen own={!!chosenFor(names.uses, r)} rule={!!rule} /> : <Fit of={fits.get(r.key) ?? null} missing={needs.some((n) => !n.signal && values[n.name]?.trim() && !valueFor(values[n.name]!, r.message))} />}</td>
                </tr>
              )
            })}
          </tbody>
        </table>
        {!shown.length && <p className="empty">No checksum matches this filter.</p>}
      </div>
      <p className="small many-sum" role="status">
        <b>{formatCount(selected.length)} of {messages(rows.length)} selected.</b>
        {unlike > 0 && <span className="error-text"> The algorithm does not fit {formatCount(unlike)} of them.</span>}
        {replaced > 0 && <span> {formatCount(replaced)} {replaced === 1 ? 'is' : 'are'} OK already and will use this algorithm instead.</span>}
        <span className="muted"> This holds for all your recordings.</span>
      </p>
      <footer>
        <span className="error-text" role="alert">{save.error?.message}</span>
        <button type="button" className="primary" disabled={!ready || save.isPending} title={written && !name.trim() ? 'Enter a name for the algorithm first' : undefined} onClick={() => save.mutate()}>{count === rows.length ? `Apply to all ${messages(count)}` : `Apply to ${messages(count)}`}</button>
      </footer>
    </form>
  )
}

const Chosen = ({ own, rule }: { own: boolean; rule: boolean }) => (own ? <>Your choice is removed</> : <span className="muted" title={rule ? 'Change it in “Counter and CRC names”' : undefined}>{rule ? 'Chosen with a wildcard' : 'Automatic already'}</span>)

function Fit({ of, missing }: { of: RowFit | null; missing: boolean }) {
  if (!of) return <span className="muted">–</span>
  if (missing) return <span className="error-text">No value for this message</span>
  if (!of.frames) return <span className="muted" title={of.problem ?? undefined}>{of.problem}</span>
  const all = of.right === of.frames
  if (of.fits) return <span className="good">{all ? `Fits all ${formatCount(of.frames)} frames` : `Fits ${formatCount(of.right)} of ${formatCount(of.frames)} frames`}</span>
  if (all) return <span className="muted" title="The frames hardly change, so another algorithm can give the same result">Fits, but the frames hardly change</span>
  return <span className="error-text">Fits {formatCount(of.right)} of {formatCount(of.frames)} frames</span>
}
