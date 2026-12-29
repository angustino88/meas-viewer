import { type KeyboardEvent, type ReactNode, useId, useRef, useState } from 'react'
import { Icon } from './ui'

/** `more`: what else there is to know about it, on the right */
export interface Before { value: string; more?: string }
interface Props {
  label: string
  value: string
  set: (value: string) => void
  before: Before[] // what was entered earlier, the latest first
  pick?: (value: string) => void // if more happens than with typing
  forget?: (value: string) => void
  children?: ReactNode // below the field
  required?: boolean; autoFocus?: boolean; maxLength?: number; placeholder?: string
}
const WIDEST = 720

/** A text field with a list of what was entered before. Typing finds in it, and anything else can be entered too. */
export function HistoryField({ label, value, set, before, pick = set, forget, children, ...input }: Props) {
  const id = useId()
  const field = useRef<HTMLSpanElement>(null)
  const text = useRef<HTMLInputElement>(null)
  const [listed, setListed] = useState<'all' | 'found' | null>(null)
  const [at, setAt] = useState(-1)
  const [place, setPlace] = useState({})
  const find = listed === 'found' ? value.trim().toLowerCase() : ''
  const shown = before.filter((b) => b.value.toLowerCase().includes(find) && !(find && b.value === value))
  const open = !!listed && shown.length > 0

  function show(what: 'all' | 'found') {
    const box = field.current!.getBoundingClientRect()
    setPlace({ left: box.left, top: box.bottom + 2, minWidth: box.width, maxWidth: Math.min(WIDEST, innerWidth - box.left - 8), maxHeight: Math.max(Math.min(280, innerHeight - box.bottom - 10), 90) })
    setListed(what)
    setAt(-1)
  }
  const close = () => setListed(null)
  const choose = (chosen: Before) => { pick(chosen.value); close() }
  const drop = (chosen: Before) => { forget!(chosen.value); setAt(-1); text.current?.focus() }
  function press(e: KeyboardEvent) {
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
      if (!open) { if (e.key === 'ArrowUp' || !before.length) return; show('all'); setAt(0) }
      else {
        const next = Math.min(Math.max(at + (e.key === 'ArrowDown' ? 1 : -1), 0), shown.length - 1)
        setAt(next)
        document.getElementById(`${id}-${next}`)?.scrollIntoView({ block: 'nearest' })
      }
    } else if (!open) return
    else if (e.key === 'Enter' && shown[at]) choose(shown[at])
    else if (e.key === 'Delete' && e.shiftKey && forget && shown[at]) drop(shown[at])
    else if (e.key === 'Escape') close()
    else return
    e.preventDefault()
  }
  return (
    <div className="history-field">
      <label htmlFor={id}>{label}</label>
      <span ref={field} className="history-input">
        <input {...input} ref={text} id={id} role="combobox" aria-expanded={open} aria-controls={`${id}-list`} aria-activedescendant={open && at >= 0 ? `${id}-${at}` : undefined} autoComplete="off" spellCheck={false}
          value={value} onChange={(e) => { set(e.target.value); show('found') }} onKeyDown={press} onBlur={close} onClick={() => { if (!listed && !value) show('all') }} />
        {before.length > 0 && <button type="button" className="icon-button" tabIndex={-1} aria-label={`Used before: ${label}`} title="Used before" onMouseDown={(e) => e.preventDefault() /* the field keeps the focus */}
          onClick={() => { text.current?.focus(); if (open) close(); else show('all') }}><Icon name="down" /></button>}
      </span>
      {open && (
        <div id={`${id}-list`} className="history-list" role="listbox" aria-label={`Used before: ${label}`} style={place} onMouseDown={(e) => e.preventDefault()}>
          {shown.map((b, i) => (
            <div key={b.value} id={`${id}-${i}`} role="option" aria-selected={i === at} title={b.value} onClick={() => choose(b)}>
              <span>{b.value}</span>
              {b.more && <span className="muted">{b.more}</span>}
              {forget && <button type="button" className="icon-button" tabIndex={-1} aria-label={`Remove ${b.value} from this list`} title="Remove from this list (Shift+Delete)" onClick={(e) => { e.stopPropagation(); drop(b) }}><Icon name="close" size={14} /></button>}
            </div>
          ))}
        </div>
      )}
      {children}
    </div>
  )
}
