import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { type FormEvent, useEffect, useRef, useState } from 'react'
import { api } from '../../api/client'
import type { Algorithm, Group } from '../../api/types'
import { channelName, idText } from '../../shared/buses'
import { formatCount, formatSeconds } from '../../shared/format'
import { Dialog, Notice, Spinner } from '../../shared/ui'
import { spaceOf } from '../spaces/spaces'
import { type ChecksumOf } from './bus'
import { chosenBy, PARTS, placeOf, useFor, withAlgorithm, withUse } from './checksum'

/** Shows how a checksum is calculated, with real frames. The user can choose a standard, or add an algorithm. */
export function ChecksumDialog({ of, onClose, measurementId, groups, mine }: { of: ChecksumOf | null; onClose: () => void; measurementId: string; groups: Group[]; mine: boolean }) {
  return (
    <Dialog title={of ? `Checksum ${of.message}.${of.signal}` : ''} open={!!of} onClose={onClose} className="checksum-dialog">
      {of && <Loaded of={of} measurementId={measurementId} groups={groups} mine={mine} done={onClose} />}
    </Dialog>
  )
}

type Names = Awaited<ReturnType<typeof api.checkNames>>
interface Props { of: ChecksumOf; measurementId: string; groups: Group[]; mine: boolean; done: () => void }

function Loaded(props: Props) {
  const workspace = spaceOf(props.measurementId)
  const names = useQuery({ queryKey: ['check-names', workspace], queryFn: () => api.checkNames(workspace), staleTime: 0, gcTime: 0 })
  if (names.error) return <Notice tone="error">{names.error.message}</Notice>
  return names.data ? <Form names={names.data} workspace={workspace} {...props} /> : <Spinner label="Loading" />
}

const NEW = '\n' // no name of an algorithm
const AUTOMATIC = ''

/** What is tried with the recording, once the user stops typing. */
function useTried<T>(now: T): [tried: T, waiting: boolean] {
  const text = JSON.stringify(now)
  const [tried, setTried] = useState(text)
  useEffect(() => {
    const timer = setTimeout(() => setTried(text), 300)
    return () => clearTimeout(timer)
  }, [text])
  return [JSON.parse(tried) as T, tried !== text]
}

const readByte = (text: string) => (/^\d+$/.test(text.trim()) ? Number(text) : null)

function Form({ of, names, workspace, measurementId, groups, mine, done }: Props & { names: Names; workspace: string | null }) {
  const client = useQueryClient()
  const old = mine ? useFor(names.uses, of.message, of.signal) : null
  const [chosen, setChosen] = useState(old?.algorithm ?? AUTOMATIC)
  const [drafts, setDrafts] = useState<Record<string, Algorithm>>({}) // what the user has written
  const [values, setValues] = useState(old?.values ?? of.values)
  const [first, setFirst] = useState(String((old ?? of).first ?? ''))
  const [last, setLast] = useState(String((old ?? of).last ?? ''))
  const [message, setMessage] = useState(old ? old.message : of.message)
  const [signal, setSignal] = useState(old?.signal ?? of.signal)
  const text = useRef<HTMLTextAreaElement>(null)

  const own = names.algorithms.find((a) => a.name === chosen)
  const known = names.known.find((k) => k.name === chosen)
  const restoring = mine && of.given && chosen === AUTOMATIC // what it would find is not known yet
  const editable = mine && (chosen === NEW || !!own)
  const { name, formula } = drafts[chosen] ?? own ?? known ?? { name: '', formula: (chosen !== NEW && !restoring && of.formula) || '' }
  const found = chosen === AUTOMATIC && !of.given // its formula has all that it needs
  const protect = found || (chosen === AUTOMATIC && !mine) ? { first: of.first, last: of.last } : { first: readByte(first), last: readByte(last) }

  const { channel, can_id, extended } = of
  const pdu = of.pdu ? of.message : null
  const [tried, typing] = useTried({ channel, can_id, extended, pdu, signal: of.signal, formula, ...(found && !of.from_file ? { values: {}, first: null, last: null } : { values: found ? of.values : values, ...protect }) })
  const result = useQuery({
    queryKey: ['checksum', measurementId, tried],
    queryFn: () => api.tryChecksum(measurementId, tried),
    enabled: !!tried.formula.trim(),
    placeholderData: keepPreviousData,
    retry: false,
  })
  const waiting = typing || result.isPlaceholderData || result.isFetching
  const data = formula.trim() ? result.data : undefined
  const needs = found && !of.from_file || !formula.trim() ? [] : (data?.needs ?? [])

  const save = useMutation({
    mutationFn: () => {
      const { algorithms, uses } = editable ? withAlgorithm(names, own ? own.name : null, { name: name.trim(), formula }) : names
      const before = old && uses[names.uses.indexOf(old)]!
      const needed = Object.fromEntries(Object.entries(values).filter(([x, value]) => value.trim() && needs.some((n) => n.name === x)))
      const now = chosen === AUTOMATIC ? null : { message: message.trim(), signal: signal.trim(), algorithm: name.trim(), values: needed, ...protect }
      return api.saveCheckNames(workspace, { counters: names.counters, checksums: names.checksums, algorithms, uses: withUse(uses, before, now) })
    },
    onSuccess: () => {
      void client.invalidateQueries({ queryKey: ['bus'] }) // of every recording
      void client.invalidateQueries({ queryKey: ['frames'] }) // the trace can leave checksums out
      done()
    },
  })
  const ready = chosen === AUTOMATIC ? !!old : !!formula.trim() && !!name.trim() && !!signal.trim() && !(result.error && !waiting)
  const submit = (e: FormEvent) => { e.preventDefault(); if (ready) save.mutate() }

  const change = <T,>(set: (value: T) => void) => (value: T) => { set(value); save.reset() }
  const write = (next: Partial<Algorithm>) => { setDrafts({ ...drafts, [chosen]: { name, formula, ...next } }); save.reset() }
  /** Starts a new algorithm with the formula that is shown. */
  const copy = (from = formula) => { setDrafts({ ...drafts, [NEW]: { name: '', formula: from } }); setChosen(NEW); save.reset() }
  function insert(part: string) {
    const { selectionStart: from, selectionEnd: to } = text.current!
    write({ formula: formula.slice(0, from) + part + formula.slice(to) })
    requestAnimationFrame(() => { text.current?.focus(); text.current?.setSelectionRange(from + part.length, from + part.length) })
  }
  const others = own ? names.uses.filter((u) => u.algorithm === own.name && u !== old) : []
  const signals = chosenBy({ message, signal }, groups)
  const about = found ? (of.from_file ? 'The ARXML file says how this checksum is calculated: its end-to-end protection has the profile, the Data ID and the protected bytes.' : of.formula ? 'The viewer has found this by itself. Its constant stands for the start value, the final XOR and the Data ID together.' : 'The viewer does not know how this checksum is calculated. Choose an algorithm, or add the one of your customer.')
    : known ? known.about : chosen === NEW ? 'Write down how the checksum is calculated. With a name, you can use it for all messages of this customer.'
      : others.length ? `Also used for ${others.slice(0, 3).map(placeOf).join(', ')}${others.length > 3 ? ` and ${formatCount(others.length - 3)} more` : ''}. A change holds for all of them.` : null

  return (
    <form onSubmit={submit}>
      <div className="checksum-choice">
        {mine ? (
          <label>Algorithm
            <select value={chosen} onChange={(e) => change(setChosen)(e.target.value)}>
              <option value={AUTOMATIC}>Automatic{!of.given && of.formula ? `: ${of.algorithm}${of.from_file ? ' from the ARXML file' : ''}` : ''}</option>
              <option value={NEW}>New algorithm …</option>
              {names.algorithms.length > 0 && <optgroup label="My algorithms">{names.algorithms.map((a) => <option key={a.name}>{a.name}</option>)}</optgroup>}
              {[...new Set(names.known.map((k) => k.group))].map((group) => <optgroup key={group} label={group}>{names.known.filter((k) => k.group === group).map((k) => <option key={k.name}>{k.name}</option>)}</optgroup>)}
            </select>
          </label>
        ) : <p><b>{of.algorithm || 'Unknown algorithm'}</b></p>}
        {editable && <label>Name<input value={name} maxLength={100} placeholder="Customer A, CRC-8" onChange={(e) => write({ name: e.target.value })} /></label>}
        {mine && !editable && formula && <button type="button" onClick={() => copy()}>Change a copy</button>}
      </div>
      <p className="muted small">{channelName(channel)}, {of.pdu ? 'in container ' : 'ID '}{idText(of)}. {mine ? about : 'You can only view this recording, so you cannot change how it is checked.'}{restoring && `The viewer looks for the algorithm by itself after saving${old && chosenBy(old, groups).length > 1 ? `, for all signals of ${placeOf(old)}` : ''}.`}</p>
      {editable ? (
        <>
          <label>How it is calculated
            <textarea ref={text} aria-label="How it is calculated" rows={Math.min(12, Math.max(3, formula.split('\n').length + 1))} spellCheck={false} maxLength={10_000} value={formula} placeholder={'crc8(0x1D, 0, 0, DataID, DataID >> 8, data)'} onChange={(e) => write({ formula: e.target.value })} />
          </label>
          <div className="computed-insert">
            {PARTS.map(([title, part, meaning]) => <button key={title} type="button" title={`${part.trim()}\n${meaning}`} onClick={() => insert(part)}>{title}</button>)}
          </div>
        </>
      ) : formula && <pre className="checksum-formula">{formula}</pre>}
      {needs.length > 0 && (
        <fieldset className="quick" disabled={!mine || found}>
          <legend>{found ? 'Values from the ARXML file' : 'Values for this message'}</legend>
          <div className="checksum-values">
            {needs.map((n) => (
              <label key={n.name}>{n.name}
                <textarea aria-label={n.name} rows={Math.min(6, ((found ? of.values : values)[n.name] ?? '').split('\n').length)} spellCheck={false} value={(found ? of.values : values)[n.name] ?? ''} placeholder={n.signal ? `Signal ${n.signal}` : n.name === 'DataIDList' ? '0x12, 0x34, … (16 numbers)' : '0x1234'} onChange={(e) => change(setValues)({ ...values, [n.name]: e.target.value })} />
              </label>
            ))}
          </div>
          {!found && <p className="muted small">A number, several numbers, or the name of a signal. For many messages, paste two columns of a spreadsheet: message and number, one message per line.</p>}
        </fieldset>
      )}
      <div className={`checksum-result ${waiting ? 'stale' : ''}`} role="status">
        {!formula.trim() ? <p className="muted small">The result for the frames of this recording appears here.</p>
          : result.error && !waiting ? <p className="error-text small">{result.error.message}</p>
            : !data ? <Spinner label="Calculating" /> : (
              <>
                {data.problem && <p className="error-text small">{data.problem}</p>}
                {data.frames > 0 && <p>{data.right === data.frames ? <b>All {formatCount(data.frames)} frames fit.</b> : <><b className="error-text">{formatCount(data.right)} of {formatCount(data.frames)} frames fit.</b> These do not:</>}</p>}
                {data.better && mine && <p className="small">The difference is always the same, so a start value, a final XOR or a Data ID is not right.{' '}<button type="button" className="link" onClick={() => (editable ? write({ formula: data.better! }) : copy(data.better!))}>Add {data.better.slice(data.better.lastIndexOf(' ', data.better.lastIndexOf(' ') - 1) + 1)}</button></p>}
                {data.rows.length > 0 && (
                  <table className="data-table">
                    <thead><tr><th className="right">Time (s)</th><th>Data</th><th className="right">In the frame</th><th className="right">Calculated</th></tr></thead>
                    <tbody>{data.rows.map((r, i) => <tr key={i}><td className="right">{formatSeconds(r.t_ns, 6)}</td><td className="bytes" title={r.data}>{r.data}</td><td className="right">{r.received}</td><td className={`right ${r.received === r.computed ? '' : 'error-text'}`}>{r.computed}</td></tr>)}</tbody>
                  </table>
                )}
              </>
            )}
      </div>
      {mine && chosen !== AUTOMATIC && (
        <>
          <div className="checksum-for">
            <label>Use it for message<input value={message} maxLength={200} placeholder="All messages" onChange={(e) => change(setMessage)(e.target.value)} /></label>
            <label>and signal<input value={signal} maxLength={200} onChange={(e) => change(setSignal)(e.target.value)} /></label>
            <label title="Only these bytes go into “data”. The first one is byte 0">Protected bytes<span><input value={first} inputMode="numeric" maxLength={3} placeholder="0" aria-label="First protected byte" onChange={(e) => change(setFirst)(e.target.value)} /> to <input value={last} inputMode="numeric" maxLength={3} placeholder="end" aria-label="Last protected byte" onChange={(e) => change(setLast)(e.target.value)} /></span></label>
          </div>
          <p className="small names-found" title={signals.join('\n')}>
            {signals.length ? <><b>{formatCount(signals.length)} signal{signals.length > 1 ? 's' : ''} in this recording:</b> {signals.slice(0, 4).join(', ')}{signals.length > 4 && ' …'}</> : 'No signal in this recording has this name.'}
            <span className="muted"> * stands for any text. This holds for all your recordings.</span>
          </p>
        </>
      )}
      <footer>
        <span className="error-text" role="alert">{save.error?.message}</span>
        {mine && <button type="submit" className="primary" disabled={save.isPending || !ready}>Save and check</button>}
      </footer>
    </form>
  )
}
