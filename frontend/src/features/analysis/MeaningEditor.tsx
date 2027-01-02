import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { useId, useState } from 'react'
import { api } from '../../api/client'
import type { Adjust, Group, MeaningOfNumber, Meanings } from '../../api/types'
import { Notice, Spinner } from '../../shared/ui'
import { nameOf, unknownOf, withoutChoice } from './meanings'
import { type Draft, NO_ADJUST, partOf } from './vehicle'
import { withLikeIt } from './vehicleMap'

const numberIn = (text: string) => { const n = Number(text.trim().replace(',', '.')); return text.trim() && Number.isFinite(n) ? n : null }

/** The numbers of one input with their meanings, and its factor, offset and unit. */
export function MeaningEditor({ measurementId, input, label, groups, current, onChange }: {
  measurementId: string; input: string; label: string; groups: Group[]; current: Draft; onChange: (adjust: Adjust) => void
}) {
  const adjust = current.adjust[input] ?? NO_ADJUST
  const keys = withLikeIt(current, input)
  const ids = [...new Set(keys.map((key) => current.signals[key]!))].slice(0, 1000)
  const car = partOf(current, groups, false)
  const only = <T,>(all: Record<string, T>) => Object.fromEntries(Object.entries(all).filter(([role]) => input === 'gear' && (role === 'steering' || role === 'yaw_rate')))
  const body = { input, ids, values: adjust.values, unit: adjust.unit, signals: only(car.signals), adjust: only(car.adjust) }
  const { data, error } = useQuery({
    queryKey: ['meanings', measurementId, body],
    queryFn: ({ signal }) => api.meanings(measurementId, body, signal),
    placeholderData: keepPreviousData, staleTime: Infinity, retry: false,
    refetchInterval: (q) => (q.state.data?.status === 'pending' ? 600 : false),
  })
  if (error) return <div className="meanings"><Notice tone="error">{error.message}</Notice></div>
  if (data?.status !== 'ready') return <div className="meanings"><Spinner label="Reading the numbers of this signal" /></div>

  const say = (number: string, text: string) => {
    const { [number]: _, ...rest } = adjust.values
    onChange({ ...adjust, values: text ? { ...rest, [number]: text } : rest })
  }
  const unknown = unknownOf(data).length
  const noReverse = input === 'gear' && data.reverse === null && !data.numbers.some((x) => (x.own || x.means || x.alone) === 'reverse')
  return (
    <div className="meanings" role="group" aria-label={`Meaning of ${label}`}>
      {data.many && <p className="muted small">This signal has too many different values for a list of states. Make sure that you selected the correct signal.</p>}
      {data.numbers.map((x) => <OneNumber key={x.number} x={x} data={data} own={adjust.values[x.number] ?? ''} onChange={(text) => say(x.number, text)} />)}
      {data.reverse !== null && (
        <p className="meaning-hint small">
          In {data.reverse} the car turns against its steering wheel, so this is probably the reverse gear. <button type="button" onClick={() => say(data.reverse!, 'reverse')}>Use {data.reverse} as reverse</button>
        </p>
      )}
      {noReverse && <p className="muted small">No number is the reverse gear. If the car drives backwards, choose it here.</p>}
      {unknown > 0 && <p className="muted small">{unknown === 1 ? 'One number is' : `${unknown} numbers are`} unknown. Select what {unknown === 1 ? 'it means' : 'they mean'}.</p>}
      <NewNumber state={data.state} taken={data.numbers.map((x) => x.number)} onAdd={(number) => say(number, data.state ? data.choices[0]! : 'invalid')} />
      {data.scaled && (
        <>
          <Field label="Factor" title="factor × value + offset" value={String(adjust.factor)} read={(text) => { const n = numberIn(text); return n || null }} onChange={(factor) => onChange({ ...adjust, factor })} />
          <Field label="Offset" title="factor × value + offset, in the unit below" value={String(adjust.offset)} read={numberIn} onChange={(offset) => onChange({ ...adjust, offset })} />
          <Field label="Unit" title="The unit after the factor and the offset. Empty: as in the file" value={adjust.unit} placeholder={data.unit || 'none'} problem={data.unit_problem} note={data.unit_usual && `Without a unit, ${data.unit_usual} is used`} read={(text) => text.trim().slice(0, 32)} onChange={(unit) => onChange({ ...adjust, unit })} />
        </>
      )}
      {keys.length > 1 && <p className="muted small">For {keys.length} signals of the same kind.</p>}
      {current.adjust[input] && <button type="button" onClick={() => onChange(NO_ADJUST)}>As in the file again</button>}
    </div>
  )
}

const OTHER = '\0other'
function OneNumber({ x, data, own, onChange }: { x: MeaningOfNumber; data: Meanings; own: string; onChange: (text: string) => void }) {
  const [writing, setWriting] = useState(false)
  const chosen = data.choices.includes(own.trim().toLowerCase()) ? own.trim().toLowerCase() : own
  const free = !!chosen && !data.choices.includes(chosen)
  return (
    <div className={`meaning${x.here === false ? ' away' : ''}`} title={x.here === false ? 'Not in this recording' : undefined}>
      <span><b>{x.number}</b> {x.text}</span>
      {writing ? (
        <input autoFocus defaultValue={free ? own : x.text} maxLength={255} aria-label={`Text of ${x.number}`}
          onKeyDown={(e) => { if (e.key === 'Enter') e.currentTarget.blur(); if (e.key === 'Escape') setWriting(false) }}
          onBlur={(e) => { setWriting(false); onChange(e.target.value.replaceAll('|', '/').trim()) }} />
      ) : (
        <select value={chosen} title={own ? undefined : x.means ? `From the text “${x.text}” in the file` : x.alone ? 'From the number itself' : undefined} aria-label={`Meaning of ${x.number}`} className={!own && data.understood && data.state && !x.means && !x.alone ? 'unknown' : ''}
          onChange={(e) => (e.target.value === OTHER ? setWriting(true) : onChange(e.target.value))}>
          <option value="">{withoutChoice(x, data)}</option>
          {data.choices.map((c) => <option key={c} value={c}>{nameOf(c)}</option>)}
          {free && <option value={own}>{own}{x.own && ` = ${x.own}`}</option>}
          {data.free && <option value={OTHER}>Another text…</option>}
        </select>
      )}
    </div>
  )
}

function NewNumber({ state, taken, onAdd }: { state: boolean; taken: string[]; onAdd: (number: string) => void }) {
  const [text, setText] = useState('')
  const n = numberIn(text)
  const good = n !== null && !taken.includes(String(n))
  return (
    <form className="vehicle-role" title={state ? 'A number that is not in this recording' : 'A number that does not represent a measured value, such as 4095'} onSubmit={(e) => { e.preventDefault(); if (good) { onAdd(String(n)); setText('') } }}>
      <span>{state ? 'Another number' : 'Invalid number'}</span>
      <input inputMode="decimal" value={text} aria-label={state ? 'Another number' : 'Invalid number'} aria-invalid={!!text && !good} onChange={(e) => setText(e.target.value)} />
      <button type="submit" disabled={!good}>Add</button>
    </form>
  )
}

/** It counts when it is finished, because every change is calculated and drawn. */
function Field<T extends string | number>({ label, title, value, placeholder, problem, note, read, onChange }: { label: string; title: string; value: string; placeholder?: string; problem?: string; note?: string; read: (text: string) => T | null; onChange: (value: T) => void }) {
  const [text, setText] = useState<string | null>(null) // null: not being typed
  const id = useId()
  const says = text === null ? problem || note : '' // it is about the value before
  const done = () => { const v = text === null ? null : read(text); setText(null); if (v !== null && String(v) !== value) onChange(v) }
  return (
    <label className="vehicle-role" title={title}>
      <span>{label}</span>
      <input value={text ?? value} placeholder={placeholder} aria-invalid={text === null ? !!problem : read(text) === null} aria-describedby={says ? id : undefined} onChange={(e) => setText(e.target.value)} onBlur={done} onKeyDown={(e) => { if (e.key === 'Enter') done() }} />
      {says && <small id={id} className={problem ? 'error-text' : 'muted'} role={problem ? 'alert' : undefined}>{says}</small>}
    </label>
  )
}
