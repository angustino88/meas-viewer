import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { type FormEvent, useState } from 'react'
import { api } from '../../api/client'
import type { Algorithm, Group } from '../../api/types'
import { channelName, idText } from '../../shared/buses'
import { formatCount, formatSeconds } from '../../shared/format'
import { Dialog, Notice, Spinner } from '../../shared/ui'
import { spaceOf } from '../spaces/spaces'
import { type ChecksumOf } from './bus'
import { chosenBy, messageName, placeOf, useFor, withAlgorithm, withUse } from './checksum'
import { AlgorithmSelect, AUTOMATIC, FormulaField, type Names, NEW, ProtectedBytes, readByte, useTried, ValueFields } from './checksumFields'
import type { ManyStart } from './manyChecksums'

/** Shows how a checksum is calculated, with real frames. The user can choose a standard, or add an algorithm. */
export function ChecksumDialog({ of, onClose, onMany, measurementId, groups, mine }: { of: ChecksumOf | null; onClose: () => void; onMany: (start: ManyStart) => void; measurementId: string; groups: Group[]; mine: boolean }) {
  return (
    <Dialog title={of ? `Checksum ${of.message}.${of.signal}` : ''} open={!!of} onClose={onClose} className="checksum-dialog">
      {of && <Loaded of={of} measurementId={measurementId} groups={groups} mine={mine} done={onClose} onMany={(start) => { onClose(); onMany(start) }} />}
    </Dialog>
  )
}

interface Props { of: ChecksumOf; measurementId: string; groups: Group[]; mine: boolean; done: () => void; onMany: (start: ManyStart) => void }

function Loaded(props: Props) {
  const workspace = spaceOf(props.measurementId)
  const names = useQuery({ queryKey: ['check-names', workspace], queryFn: () => api.checkNames(workspace), staleTime: 0, gcTime: 0 })
  if (names.error) return <Notice tone="error">{names.error.message}</Notice>
  return names.data ? <Form names={names.data} workspace={workspace} {...props} /> : <Spinner label="Loading" />
}

function Form({ of, names, workspace, measurementId, groups, mine, done, onMany }: Props & { names: Names; workspace: string | null }) {
  const client = useQueryClient()
  const old = mine ? useFor(names.uses, of.message, of.signal) : null
  const [chosen, setChosen] = useState(old?.algorithm ?? AUTOMATIC)
  const [drafts, setDrafts] = useState<Record<string, Algorithm>>({}) // what the user has written
  const [values, setValues] = useState(old?.values ?? of.values)
  const [first, setFirst] = useState(String((old ?? of).first ?? ''))
  const [last, setLast] = useState(String((old ?? of).last ?? ''))
  const [message, setMessage] = useState(old ? old.message : messageName(of.message))
  const [signal, setSignal] = useState(old?.signal ?? of.signal)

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
  const others = own ? names.uses.filter((u) => u.algorithm === own.name && u !== old) : []
  const signals = chosenBy({ message, signal }, groups)
  const about = found ? (of.from_file ? 'The ARXML file says how this checksum is calculated: its end-to-end protection has the profile, the Data ID and the protected bytes.' : of.formula ? 'The viewer has found this by itself. Its constant stands for the start value, the final XOR and the Data ID together.' : 'The viewer does not know how this checksum is calculated. Choose an algorithm, or add the one of your customer.')
    : known ? known.about : chosen === NEW ? 'Write down how the checksum is calculated. With a name, you can use it for all messages of this customer.'
      : others.length ? `Also used for ${others.slice(0, 3).map(placeOf).join(', ')}${others.length > 3 ? ` and ${formatCount(others.length - 3)} more` : ''}. A change holds for all of them.` : null

  return (
    <form onSubmit={submit}>
      <div className="checksum-choice">
        {mine ? (
          <AlgorithmSelect names={names} value={chosen} onChange={change(setChosen)}>
            <option value={AUTOMATIC}>Automatic{!of.given && of.formula ? `: ${of.algorithm}${of.from_file ? ' from the ARXML file' : ''}` : ''}</option>
          </AlgorithmSelect>
        ) : <p><b>{of.algorithm || 'Unknown algorithm'}</b></p>}
        {editable && <label>Name<input value={name} maxLength={100} placeholder="Customer A, CRC-8" onChange={(e) => write({ name: e.target.value })} /></label>}
        {mine && !editable && formula && <button type="button" onClick={() => copy()}>Change a copy</button>}
      </div>
      <p className="muted small">{channelName(channel)}, {of.pdu ? 'in container ' : 'ID '}{idText(of)}. {mine ? about : 'You can only view this recording, so you cannot change how it is checked.'}{restoring && `The viewer looks for the algorithm by itself after saving${old && chosenBy(old, groups).length > 1 ? `, for all signals of ${placeOf(old)}` : ''}.`}</p>
      {editable ? (
        <FormulaField formula={formula} onChange={(formula) => write({ formula })} />
      ) : formula && <pre className="checksum-formula">{formula}</pre>}
      {needs.length > 0 && (
        <ValueFields title={found ? 'Values from the ARXML file' : 'Values for this message'} needs={needs} values={found ? of.values : values} onChange={change(setValues)} disabled={!mine || found}>
          {!found && <p className="muted small">A number, several numbers, or the name of a signal. For many messages, paste two columns of a spreadsheet: message and number, one message per line.</p>}
        </ValueFields>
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
            <ProtectedBytes first={first} last={last} onFirst={change(setFirst)} onLast={change(setLast)} />
          </div>
          <p className="small names-found" title={signals.join('\n')}>
            {signals.length ? <><b>{formatCount(signals.length)} signal{signals.length > 1 ? 's' : ''} in this recording:</b> {signals.slice(0, 4).join(', ')}{signals.length > 4 && ' …'}</> : 'No signal in this recording has this name.'}
            <span className="muted"> * stands for any text. This holds for all your recordings.</span>
          </p>
        </>
      )}
      <footer>
        <span className="error-text" role="alert">{save.error?.message}</span>
        {mine && chosen !== AUTOMATIC && <button type="button" title="Tries this algorithm with every checksum of the recording. Then you choose the messages" onClick={() => onMany({ algorithm: chosen, draft: drafts[chosen] ?? null, values, first, last, of })}>Use it for many messages</button>}
        {mine && <button type="submit" className="primary" disabled={save.isPending || !ready}>Save and check</button>}
      </footer>
    </form>
  )
}
