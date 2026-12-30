import { useQuery } from '@tanstack/react-query'
import { type FormEvent, useEffect, useMemo, useState } from 'react'
import { api } from '../../api/client'
import type { Change, ChangeableSignal, ChangeKind, Group, Identifier, Measurement } from '../../api/types'
import { channelName } from '../../shared/buses'
import { formatCanId, formatDelta, formatValue } from '../../shared/format'
import { Spinner } from '../../shared/ui'
import { NO_FILTER } from '../trace/state'
import { useWorkspace } from '../workspace/store'
import { type Form, isOfSignal, KINDS, read, shortSeconds } from './changes'
import { betweenProbes } from './open'

interface Props {
  m: Measurement
  groups: Group[]
  known: Identifier[]
  start: Form
  old: boolean
  repair: boolean
  onCancel: () => void
  onDone: (change: Change) => void
}

const MANY = 12 // messages, from which on they can be searched

/** One change: what, where and when. */
export function ChangeForm({ m, groups, known, start, old, repair, onCancel, onDone }: Props) {
  const [form, setForm] = useState(start)
  const [search, setSearch] = useState('')
  const [tried, setTried] = useState(false)
  const set = (next: Partial<Form>) => setForm((f) => ({ ...f, ...next }))
  const { kind } = form
  const adds = kind === 'insert'
  const ofSignal = isOfSignal(kind)

  // A signal is often known better than the message that has it.
  const signalsOf = useMemo(() => {
    const byGroup = new Map<string, string[]>()
    for (const g of groups) if (g.kind === 'decoded') byGroup.set(`${g.name}\n${g.source}`, g.signals.map((s) => s.name))
    return (i: Identifier) => byGroup.get(`${i.name}\n${channelName(i.channel)}`) ?? []
  }, [groups])
  const words = search.toLowerCase().split(/\s+/).filter(Boolean)
  const usable = useMemo(() => known.filter((i) => !ofSignal || i.name).sort((a, b) => a.channel - b.channel || (a.name ?? '~').localeCompare(b.name ?? '~') || a.can_id - b.can_id), [known, ofSignal])
  const listed = usable.filter((i) => {
    if (i.key === form.message) return true
    const text = [i.name, formatCanId(i.can_id, i.extended), ...signalsOf(i)].join(' ').toLowerCase()
    return words.every((w) => text.includes(w))
  })
  const channels = [...new Set(listed.map((i) => i.channel))]
  const chosen = known.find((i) => i.key === form.message)

  const message = useQuery({
    queryKey: ['frames', m.id, 'changeable', form.message], queryFn: () => api.changeable(m.id, chosen!),
    enabled: !!chosen, staleTime: Infinity,
  })
  const signals = message.data?.signals ?? []
  const offered = kind === 'invert' ? signals.filter((s) => s.role === 'checksum') : signals
  const signal = offered.find((s) => s.name === form.signal)
  useEffect(() => { // the one that was searched for, or the only one
    if (!message.data || !ofSignal || signal) return
    const wanted = words.length ? offered.filter((s) => words.every((w) => s.name.toLowerCase().includes(w))) : []
    set({ signal: wanted.length === 1 ? wanted[0]!.name : offered.length === 1 ? offered[0]!.name : '' })
  }, [message.data, kind])
  const unknown = signals.filter((s) => s.role === 'checksum' && !s.known).map((s) => s.name)

  // A message that is added begins with the content that it has at this time.
  const at = form.start.trim() ? Number(form.start.replace(',', '.')) * 1e9 : 0
  const now = useQuery({
    queryKey: ['frames', m.id, 'latest', 'changes', form.message, at],
    queryFn: () => api.latestFrames(m.id, { ...NO_FILTER, messages: { hide: false, keys: [form.message] } }, at),
    enabled: adds && !!chosen && !form.data && Number.isFinite(at), staleTime: Infinity,
  })
  const sample = now.data?.find((r) => !r.pdu)?.data
  useEffect(() => { if (adds && sample && !form.data) set({ data: sample }) }, [sample, adds])
  useEffect(() => {
    const cycle = message.data?.cycle_ns
    if (adds && cycle && !form.cycle && !old) set({ cycle: String(Number((cycle / 1e6).toPrecision(3))) })
  }, [message.data, adds])

  const result = read(form, known, signals)
  function submit(e: FormEvent) {
    e.preventDefault()
    setTried(true)
    if (typeof result !== 'string') onDone(result)
  }
  const { view } = useWorkspace.getState()
  const probes = betweenProbes()
  const once = adds && !form.cycle.trim()
  const unit = signal?.unit ? ` ${signal.unit}` : ''
  const field = (label: string, name: 'value' | 'end_value', hint?: string) => <input inputMode="decimal" aria-label={label} placeholder={hint} value={form[name]} onChange={(e) => set({ [name]: e.target.value })} />
  return (
    <form className="change-form" onSubmit={submit}>
      <label className="form-row"><span>Change</span>
        <select value={kind} onChange={(e) => set({ kind: e.target.value as ChangeKind, isNew: false })}>
          {Object.entries(KINDS).map(([group, kinds]) => <optgroup key={group} label={group}>{Object.entries(kinds).map(([value, label]) => <option key={value} value={value}>{label}</option>)}</optgroup>)}
        </select>
      </label>
      <div className="form-row"><span>Message</span>
        <div className="change-message">
          {usable.length > MANY && !form.isNew && <input type="search" placeholder={ofSignal ? 'Search a signal or message' : 'Search'} aria-label="Search messages" value={search} onChange={(e) => setSearch(e.target.value)} />}
          <select aria-label="Message" value={form.isNew ? 'new' : form.message} onChange={(e) => set(e.target.value === 'new' ? { isNew: true, message: '', data: '', cycle: '' } : { isNew: false, message: e.target.value, signal: '', ...(adds && { data: '', cycle: '' }) })}>
            <option value="" disabled>{listed.length ? 'Choose …' : 'No message matches'}</option>
            {adds && <option value="new">A message that is not in the recording</option>}
            {channels.map((channel) => (
              <optgroup key={channel} label={channelName(channel)}>
                {listed.filter((i) => i.channel === channel).map((i) => <option key={i.key} value={i.key}>{i.name ? `${i.name} (${formatCanId(i.can_id, i.extended)})` : formatCanId(i.can_id, i.extended)}</option>)}
              </optgroup>
            ))}
          </select>
          {ofSignal && usable.length < known.length && <p className="muted small">Messages without a DBC or ARXML file are not in this list, because their signals are not known.</p>}
        </div>
      </div>
      {form.isNew && (
        <div className="form-row"><span>ID</span>
          <span className="inline">
            <input aria-label="ID" placeholder="0x123" value={form.id} onChange={(e) => set({ id: e.target.value })} />
            <label className="check"><input type="checkbox" checked={form.extended} onChange={(e) => set({ extended: e.target.checked })} /> Extended</label>
            <label className="inline">on CAN <input className="short" inputMode="numeric" value={form.channel} onChange={(e) => set({ channel: e.target.value })} /></label>
          </span>
        </div>
      )}
      {ofSignal && chosen && (
        <div className="form-row"><span>{kind === 'invert' ? 'Checksum' : 'Signal'}</span>
          {message.isPending ? <Spinner label="Reading the message" /> : (
            <div>
              <select aria-label="Signal" value={signal ? form.signal : ''} disabled={!offered.length} onChange={(e) => set({ signal: e.target.value })}>
                <option value="" disabled>{offered.length ? 'Choose …' : kind === 'invert' ? 'It has no known checksum' : 'It has no signals'}</option>
                {offered.map((s) => <option key={s.name} value={s.name}>{s.name}{s.role && kind !== 'invert' ? ` (${s.role})` : ''}</option>)}
              </select>
              {message.error && <p className="error-text small">{message.error.message}</p>}
              {signal && kind !== 'invert' && signal.min !== null && <p className="muted small">{formatValue(signal.min)} to {formatValue(signal.max)}{unit}</p>}
              {repair && kind !== 'invert' && unknown.length > 0 && <p className="small warned">The algorithm of {unknown.join(', ')} is not known, so it will be wrong after this change. Choose the algorithm in the bus health first.</p>}
              {signal?.role === 'counter' && kind === 'freeze' && <p className="muted small">So the live counter stands still, as when an ECU hangs.</p>}
            </div>
          )}
        </div>
      )}
      {(kind === 'set' || kind === 'add' || kind === 'multiply') && signal && (
        <div className="form-row"><span>{kind === 'set' ? 'Value' : kind === 'add' ? 'Offset' : 'Factor'}</span>
          <span className="inline">{kind === 'set' && signal.values.length > 0 && <States signal={signal} value={form.value} onChange={(value) => set({ value })} />}{field(kind === 'set' ? 'Value' : kind === 'add' ? 'Offset' : 'Factor', 'value', kind === 'add' ? '-5' : kind === 'multiply' ? '1.1' : undefined)}{kind !== 'multiply' && unit}</span>
        </div>
      )}
      {kind === 'ramp' && signal && <div className="form-row"><span>Values</span><span className="inline">from {field('First value', 'value')} to {field('Last value', 'end_value')}{unit}</span></div>}
      {kind === 'delay' && <label className="form-row"><span>Delay</span><span className="inline"><input inputMode="decimal" value={form.delay} placeholder="50" onChange={(e) => set({ delay: e.target.value })} /> ms{message.data?.cycle_ns ? <span className="muted small">It comes every {formatDelta(Number(message.data.cycle_ns.toPrecision(3)))}</span> : null}</span></label>}
      {adds && (
        <>
          <label className="form-row"><span>Data</span><input className="wide number" spellCheck={false} placeholder="01 A0 FF" value={form.data} onChange={(e) => set({ data: e.target.value })} /></label>
          <label className="form-row"><span>Every</span><span className="inline"><input inputMode="decimal" value={form.cycle} placeholder="only once" onChange={(e) => set({ cycle: e.target.value })} /> ms</span></label>
        </>
      )}
      <div className="form-row"><span>Time</span>
        <div>
          <span className="inline">
            {once ? 'at' : 'from'} <input inputMode="decimal" aria-label="Start in seconds" placeholder={once ? '0' : 'start'} value={form.start} onChange={(e) => set({ start: e.target.value })} />
            {!once && <>to <input inputMode="decimal" aria-label="End in seconds" placeholder="end" value={form.end} onChange={(e) => set({ end: e.target.value })} /></>} s
          </span>
          <span className="change-times">
            <button type="button" className="link" onClick={() => set({ start: '', end: '' })}>Whole recording</button>
            {view && <button type="button" className="link" onClick={() => set({ start: shortSeconds(Math.max(view.start, 0)), end: shortSeconds(Math.max(view.end, 0)) })}>Visible time</button>}
            {probes && <button type="button" className="link" onClick={() => set(probes)}>P1 to P2</button>}
          </span>
        </div>
      </div>
      <footer>
        <span className="error-text" role="alert">{tried && typeof result === 'string' && result}</span>
        <span className="buttons"><button type="button" onClick={onCancel}>Cancel</button><button type="submit" className="primary">{old ? 'Save the change' : 'Add to the list'}</button></span>
      </footer>
    </form>
  )
}

/** Fills in the number of a state. Any other number can be typed too. */
function States({ signal, value, onChange }: { signal: ChangeableSignal; value: string; onChange: (value: string) => void }) {
  const known = signal.values.some((x) => String(x.value) === value)
  return (
    <select aria-label="State" value={known ? value : ''} onChange={(e) => onChange(e.target.value)}>
      <option value="" disabled>State …</option>
      {signal.values.map((x) => <option key={x.value} value={String(x.value)}>{x.text}</option>)}
    </select>
  )
}
