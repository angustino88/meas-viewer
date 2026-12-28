import { type ReactNode, useEffect, useRef, useState } from 'react'
import type { api } from '../../api/client'
import { PARTS } from './checksum'

/** What both windows for the algorithm of a checksum have: for one message, and for many. */

export type Names = Awaited<ReturnType<typeof api.checkNames>>
export const NEW = '\n' // no name of an algorithm
export const AUTOMATIC = ''

/** What is tried with the recording, once the user stops typing. */
export function useTried<T>(now: T): [tried: T, waiting: boolean] {
  const text = JSON.stringify(now)
  const [tried, setTried] = useState(text)
  useEffect(() => {
    const timer = setTimeout(() => setTried(text), 300)
    return () => clearTimeout(timer)
  }, [text])
  return [JSON.parse(tried) as T, tried !== text]
}

export const readByte = (text: string) => (/^\d+$/.test(text.trim()) ? Number(text) : null)

export function AlgorithmSelect({ names, value, onChange, children }: { names: Names; value: string; onChange: (value: string) => void; children: ReactNode }) {
  return (
    <label>Algorithm
      <select aria-label="Algorithm" value={value} onChange={(e) => onChange(e.target.value)}>
        {children}
        <option value={NEW}>New algorithm …</option>
        {names.algorithms.length > 0 && <optgroup label="My algorithms">{names.algorithms.map((a) => <option key={a.name}>{a.name}</option>)}</optgroup>}
        {[...new Set(names.known.map((k) => k.group))].map((group) => <optgroup key={group} label={group}>{names.known.filter((k) => k.group === group).map((k) => <option key={k.name}>{k.name}</option>)}</optgroup>)}
      </select>
    </label>
  )
}

export function FormulaField({ formula, onChange }: { formula: string; onChange: (formula: string) => void }) {
  const text = useRef<HTMLTextAreaElement>(null)
  function insert(part: string) {
    const { selectionStart: from, selectionEnd: to } = text.current!
    onChange(formula.slice(0, from) + part + formula.slice(to))
    requestAnimationFrame(() => { text.current?.focus(); text.current?.setSelectionRange(from + part.length, from + part.length) })
  }
  return (
    <>
      <label>How it is calculated
        <textarea ref={text} aria-label="How it is calculated" rows={Math.min(12, Math.max(3, formula.split('\n').length + 1))} spellCheck={false} maxLength={10_000} value={formula} placeholder={'crc8(0x1D, 0, 0, DataID, DataID >> 8, data)'} onChange={(e) => onChange(e.target.value)} />
      </label>
      <div className="computed-insert">
        {PARTS.map(([title, part, meaning]) => <button key={title} type="button" title={`${part.trim()}\n${meaning}`} onClick={() => insert(part)}>{title}</button>)}
      </div>
    </>
  )
}

/** A field for each name in the algorithm, such as DataID. `signal` is used when nothing is entered. */
export function ValueFields({ title, needs, values, onChange, disabled = false, children }: { title: string; needs: { name: string; signal: string | null }[]; values: Record<string, string>; onChange: (values: Record<string, string>) => void; disabled?: boolean; children: ReactNode }) {
  return (
    <fieldset className="quick" disabled={disabled}>
      <legend>{title}</legend>
      <div className="checksum-values">
        {needs.map((n) => (
          <label key={n.name}>{n.name}
            <textarea aria-label={n.name} rows={Math.min(8, (values[n.name] ?? '').split('\n').length)} spellCheck={false} value={values[n.name] ?? ''} placeholder={n.signal ? `Signal ${n.signal}` : n.name === 'DataIDList' ? '0x12, 0x34, … (16 numbers)' : '0x1234'} onChange={(e) => onChange({ ...values, [n.name]: e.target.value })} />
          </label>
        ))}
      </div>
      {children}
    </fieldset>
  )
}

export function ProtectedBytes({ first, last, onFirst, onLast }: { first: string; last: string; onFirst: (text: string) => void; onLast: (text: string) => void }) {
  return (
    <label title="Only these bytes go into “data”. The first one is byte 0">Protected bytes<span><input value={first} inputMode="numeric" maxLength={3} placeholder="0" aria-label="First protected byte" onChange={(e) => onFirst(e.target.value)} /> to <input value={last} inputMode="numeric" maxLength={3} placeholder="end" aria-label="Last protected byte" onChange={(e) => onLast(e.target.value)} /></span></label>
  )
}
