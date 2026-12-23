import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { type FormEvent, useEffect, useRef, useState } from 'react'
import { api } from '../../api/client'
import type { ChecksumFormula, CheckNames, Group } from '../../api/types'
import { formatCanId, formatCount, formatSeconds } from '../../shared/format'
import { Dialog, Notice, Spinner } from '../../shared/ui'
import { type ChecksumOf } from './bus'
import { chosenBy, formulaFor, KNOWN, PARTS, withFormula } from './checksum'

/** Shows how a checksum is calculated, with real frames. The user can enter another algorithm. */
export function ChecksumDialog({ of, onClose, measurementId, groups, mine }: { of: ChecksumOf | null; onClose: () => void; measurementId: string; groups: Group[]; mine: boolean }) {
  return (
    <Dialog title={of ? `Checksum ${of.message}.${of.signal}` : ''} open={!!of} onClose={onClose} className="checksum-dialog">
      {of && <Loaded of={of} measurementId={measurementId} groups={groups} mine={mine} done={onClose} />}
    </Dialog>
  )
}

interface Props { of: ChecksumOf; measurementId: string; groups: Group[]; mine: boolean; done: () => void }

function Loaded(props: Props) {
  const names = useQuery({ queryKey: ['check-names'], queryFn: api.checkNames, staleTime: 0, gcTime: 0 })
  if (names.error) return <Notice tone="error">{names.error.message}</Notice>
  return names.data ? <Form names={names.data} {...props} /> : <Spinner label="Loading" />
}

function Form({ of, names, measurementId, groups, mine, done }: Props & { names: CheckNames }) {
  const client = useQueryClient()
  const old = mine ? formulaFor(names.formulas, of.message, of.signal) : null
  const [formula, setFormula] = useState((of.given && old?.formula) || of.formula || '')
  const [message, setMessage] = useState(old ? old.message : of.message)
  const [signal, setSignal] = useState(old?.signal ?? of.signal)
  const [hint, setHint] = useState<string | null>(null)
  const [tried, setTried] = useState(formula) // the formula, once the user stops typing
  const text = useRef<HTMLTextAreaElement>(null)
  useEffect(() => {
    const timer = setTimeout(() => setTried(formula), 300)
    return () => clearTimeout(timer)
  }, [formula])

  const { channel, can_id, extended } = of
  const result = useQuery({
    queryKey: ['checksum', measurementId, channel, can_id, extended, of.signal, tried],
    queryFn: () => api.tryChecksum(measurementId, { channel, can_id, extended, signal: of.signal, formula: tried }),
    enabled: !!tried.trim(),
    placeholderData: keepPreviousData,
    retry: false,
  })
  const waiting = tried !== formula || result.isPlaceholderData || result.isFetching

  const save = useMutation({
    mutationFn: (now: ChecksumFormula | null) => api.saveCheckNames({ ...names, formulas: withFormula(names.formulas, old, now) }),
    onSuccess: () => {
      void client.invalidateQueries({ queryKey: ['bus'] }) // of every recording
      void client.invalidateQueries({ queryKey: ['frames'] }) // the trace can leave checksums out
      done()
    },
  })
  const submit = (e: FormEvent) => { e.preventDefault(); if (formula.trim() && signal.trim()) save.mutate({ message: message.trim(), signal: signal.trim(), formula }) }

  function write(next: string, about: string | null = null) {
    setFormula(next)
    setHint(about)
    save.reset()
  }
  function insert(part: string) {
    const { selectionStart: from, selectionEnd: to } = text.current!
    write(formula.slice(0, from) + part + formula.slice(to))
    requestAnimationFrame(() => { text.current?.focus(); text.current?.setSelectionRange(from + part.length, from + part.length) })
  }
  const found = chosenBy({ message, signal }, groups)
  const data = formula.trim() ? result.data : undefined

  return (
    <form onSubmit={submit}>
      <p className="muted small">
        CAN {channel}, ID {formatCanId(can_id, extended)}.{' '}
        {of.given ? 'This formula was entered by the owner of the recording.' : of.formula ? 'The viewer has found this algorithm by itself. Its constant stands for the start value, the final XOR and the Data ID together.' : 'The viewer does not know this algorithm. Enter how it is calculated.'}
      </p>
      <fieldset className="quick">
        <legend>Known algorithms</legend>
        <div className="quick-row plain"><div>{KNOWN.map((k) => <button key={k.title} type="button" title={k.hint} onClick={() => write(k.formula(of.counter ?? 'Counter'), k.hint)}>{k.title}</button>)}</div></div>
        {hint && <p className="muted small">{hint}</p>}
      </fieldset>
      <label>Formula
        <textarea ref={text} rows={3} spellCheck={false} maxLength={2000} value={formula} placeholder="crc8(0x1D, 0xFF, 0xFF, 0x34, 0x12, data)" onChange={(e) => write(e.target.value)} />
      </label>
      <div className="computed-insert">
        {PARTS.map(([part, meaning]) => <button key={part} type="button" title={`${part}\n${meaning}`} onClick={() => insert(part)}>{part.split('(')[0]}</button>)}
      </div>
      <div className={`checksum-result ${waiting ? 'stale' : ''}`} role="status">
        {!formula.trim() ? <p className="muted small">The result for the frames of this recording appears here.</p>
          : result.error && !waiting ? <p className="error-text small">{result.error.message}</p>
            : !data ? <Spinner label="Calculating" /> : (
              <>
                <p>{data.right === data.frames ? <b>All {formatCount(data.frames)} frames fit.</b> : <><b className="error-text">{formatCount(data.right)} of {formatCount(data.frames)} frames fit.</b> These do not:</>}</p>
                {data.better && <p className="small">The difference is always the same, so a start value, a final XOR or an ID is missing.{' '}<button type="button" className="link" onClick={() => write(data.better!)}>Add {data.better.slice(data.better.lastIndexOf(' ', data.better.lastIndexOf(' ') - 1) + 1)}</button></p>}
                <table className="data-table">
                  <thead><tr><th className="right">Time (s)</th><th>Data</th><th className="right">In the frame</th><th className="right">Calculated</th></tr></thead>
                  <tbody>{data.rows.map((r, i) => <tr key={i}><td className="right">{formatSeconds(r.t_ns, 6)}</td><td className="bytes" title={r.data}>{r.data}</td><td className="right">{r.received}</td><td className={`right ${r.received === r.computed ? '' : 'error-text'}`}>{r.computed}</td></tr>)}</tbody>
                </table>
              </>
            )}
      </div>
      {mine ? (
        <>
          <div className="checksum-for">
            <label>Use it for message<input value={message} maxLength={200} placeholder="All messages" onChange={(e) => { setMessage(e.target.value); save.reset() }} /></label>
            <label>and signal<input value={signal} maxLength={200} onChange={(e) => { setSignal(e.target.value); save.reset() }} /></label>
          </div>
          <p className="small names-found" title={found.join('\n')}>
            {found.length ? <><b>{formatCount(found.length)} signal{found.length > 1 ? 's' : ''} in this recording:</b> {found.slice(0, 4).join(', ')}{found.length > 4 && ' …'}</> : 'No signal in this recording has this name.'}
            <span className="muted"> * stands for any text. The formula holds for all your recordings.</span>
          </p>
        </>
      ) : <p className="muted small">Only the owner of this recording can change how it is checked.</p>}
      <footer>
        <span className="error-text" role="alert">{save.error?.message}</span>
        {mine && old && <button type="button" disabled={save.isPending} title="The viewer looks for the algorithm by itself again" onClick={() => save.mutate(null)}>Remove formula</button>}
        {mine && <button type="submit" className="primary" disabled={save.isPending || !formula.trim() || !signal.trim() || (!!result.error && !waiting)}>Save and check</button>}
      </footer>
    </form>
  )
}
