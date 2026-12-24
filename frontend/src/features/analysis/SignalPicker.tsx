import { type KeyboardEvent, useEffect, useId, useMemo, useRef, useState } from 'react'
import type { Group, SignalInfo } from '../../api/types'
import { formatCount } from '../../shared/format'
import { createSearch, openEnds } from '../../shared/search'
import { useHits } from '../../shared/useHits'
import { type Item, listingOf, readItem } from '../workspace/rows'
import { useWorkspace } from '../workspace/store'

const MOST = 50
const HEIGHT = 260
const NONE: Item[] = []

interface Props {
  groups: Group[]
  value: SignalInfo | null
  onPick: (signal: SignalInfo) => void
  pattern?: string | null // that was chosen instead of a signal
  onPattern?: (pattern: string) => void // where all signals with such a name can be chosen together
}

/** Text field that finds one signal of the recording. Signals in the graph come first. */
export function SignalPicker({ groups, value, onPick, pattern = null, onPattern }: Props) {
  const [listed, setListed] = useState(false)
  const [text, setText] = useState<string | null>(null) // null: nothing typed, so the field has the name of the signal
  const [at, setAt] = useState(-1) // -1: none, and Enter keeps the signal
  const focused = useRef(false) // by the click that is not finished yet
  const [place, setPlace] = useState<React.CSSProperties>({})
  const input = useRef<HTMLInputElement>(null)
  const id = useId()
  const plotted = useWorkspace((s) => s.signals)

  const typed = text ?? pattern ?? ''
  const wide = !!onPattern && /[*?]/.test(typed)
  const query = useMemo(() => ({
    // A pattern lists exactly the signals that it stands for.
    search: createSearch(typed, { mode: wide ? 'wildcards' : 'words', matchCase: false, comments: false }), read: readItem, first: (x: Item) => !!plotted[x.signal.id], most: MOST,
  }), [typed, wide, plotted])
  const { hits: shown, count, busy, search } = useHits(!listed ? NONE : listingOf(groups).usable, query)
  // Nothing has exactly such a name, but the list shows those that have it anywhere.
  const offered = !wide || (!busy && !count) ? null : !busy && search === query.search.anywhere ? openEnds(typed, 'wildcards') : typed.trim()
  const before = offered === null ? 0 : 1 // options above the signals
  // Enter means what is typed now, so it waits for the end of the search.
  const [entered, setEntered] = useState(false)
  useEffect(() => {
    if (!entered || busy) return
    setEntered(false)
    if (at === 0 && offered !== null) pickPattern(offered)
    else if (shown[at - before]) pick(shown[at - before]!.signal)
    else if (at < 0) close()
  }, [entered, busy])

  function open() {
    const box = input.current!.getBoundingClientRect()
    // The panel is at the bottom of the window, so there is often only room above.
    setPlace({ left: box.left, minWidth: box.width, ...(innerHeight - box.bottom < HEIGHT ? { bottom: innerHeight - box.top + 2 } : { top: box.bottom + 2 }) })
    setListed(true)
    setText(null)
    setAt(value || pattern ? -1 : 0)
  }
  function close() {
    setListed(false)
    setText(null)
  }
  function pick(signal: SignalInfo) {
    onPick(signal)
    close()
  }
  function pickPattern(chosen: string) {
    onPattern!(chosen)
    close()
  }
  function onKey(e: KeyboardEvent) {
    if (!listed) {
      if (e.key !== 'ArrowDown') return
      open()
    } else if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
      const next = Math.min(Math.max(at + (e.key === 'ArrowDown' ? 1 : -1), 0), shown.length + before - 1)
      setAt(next)
      document.getElementById(`${id}-${next}`)?.scrollIntoView({ block: 'nearest' })
    } else if (e.key === 'Enter') setEntered(true)
    else if (e.key === 'Escape') close()
    else return
    e.preventDefault()
  }

  const chosen = pattern ?? value?.name
  return (
    <span className="picker">
      <input ref={input} role="combobox" aria-label="Signal" aria-expanded={listed} aria-controls={id} aria-activedescendant={listed && at >= 0 && at < shown.length + before ? `${id}-${at}` : undefined}
        autoComplete="off" spellCheck={false} placeholder={chosen ?? (onPattern ? 'Signal, or *_Status' : 'Choose a signal')} className={chosen ? 'chosen' : ''} title={chosen}
        value={text ?? chosen ?? ''} onKeyDown={onKey}
        // A name with a "*" can only mean the pattern, so it is not lost when the next field is clicked.
        onBlur={() => { if (text !== null && offered !== null) pickPattern(offered); else close() }}
        // The whole name is selected: typing replaces it, and Ctrl+C copies it.
        onFocus={(e) => { open(); if (!focused.current) e.target.select() }} onMouseDown={() => { focused.current = document.activeElement !== input.current }}
        onClick={(e) => {
          const { selectionStart, selectionEnd } = e.currentTarget
          if (focused.current && selectionStart === selectionEnd) e.currentTarget.select() // unless a part was selected with the mouse
          focused.current = false
          if (!listed) open()
        }}
        onChange={(e) => { if (!listed) open(); setText(e.target.value); setAt(0); setEntered(false) }} />
      {listed && (
        <div className="picker-list" id={id} role="listbox" style={{ ...place, maxHeight: HEIGHT }} onMouseDown={(e) => e.preventDefault()}>
          {offered !== null && (
            <div id={`${id}-0`} role="option" aria-selected={at === 0} onClick={() => pickPattern(offered)}>
              <span>{busy ? 'Any signal that matches' : count === 1 ? 'The signal that matches' : `Any of the ${formatCount(count)} signals that match`} <b>{offered}</b></span>
            </div>
          )}
          {shown.map(({ signal, group }, i) => (
            <div key={signal.id} id={`${id}-${i + before}`} role="option" aria-selected={i + before === at} onClick={() => pick(signal)}>
              <span>{signal.name}</span><span className="muted small">{group.name}{group.source && ` · ${group.source}`}</span>
            </div>
          ))}
          {!shown.length && !busy && <p className="muted">No signal matches.</p>}
          {count > MOST && <p className="muted small">{formatCount(count - MOST)} more. Type to find them.</p>}
        </div>
      )}
    </span>
  )
}
