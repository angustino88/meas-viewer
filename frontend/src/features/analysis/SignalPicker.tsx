import { type KeyboardEvent, useEffect, useId, useMemo, useRef, useState } from 'react'
import type { Group, SignalInfo } from '../../api/types'
import { formatCount } from '../../shared/format'
import { createSearch } from '../../shared/search'
import { useHits } from '../../shared/useHits'
import { type Item, listingOf, readItem } from '../workspace/rows'
import { useWorkspace } from '../workspace/store'

const MOST = 50
const HEIGHT = 260
const NONE: Item[] = []

/** Text field that finds one signal of the recording. Signals in the graph come first. */
export function SignalPicker({ groups, value, onPick }: { groups: Group[]; value: SignalInfo | null; onPick: (signal: SignalInfo) => void }) {
  const [listed, setListed] = useState(false)
  const [text, setText] = useState<string | null>(null) // null: nothing typed, so the field has the name of the signal
  const [at, setAt] = useState(-1) // -1: none, and Enter keeps the signal
  const focused = useRef(false) // by the click that is not finished yet
  const [place, setPlace] = useState<React.CSSProperties>({})
  const input = useRef<HTMLInputElement>(null)
  const id = useId()
  const plotted = useWorkspace((s) => s.signals)

  const query = useMemo(() => ({
    search: createSearch(text ?? '', { mode: 'words', matchCase: false, comments: false }), read: readItem, first: (x: Item) => !!plotted[x.signal.id], most: MOST,
  }), [text, plotted])
  const { hits: shown, count, busy } = useHits(!listed ? NONE : listingOf(groups).usable, query)
  // Enter means what is typed now, so it waits for the end of the search.
  const [entered, setEntered] = useState(false)
  useEffect(() => {
    if (!entered || busy) return
    setEntered(false)
    if (shown[at]) pick(shown[at].signal)
    else if (at < 0) close()
  }, [entered, busy])

  function open() {
    const box = input.current!.getBoundingClientRect()
    // The panel is at the bottom of the window, so there is often only room above.
    setPlace({ left: box.left, minWidth: box.width, ...(innerHeight - box.bottom < HEIGHT ? { bottom: innerHeight - box.top + 2 } : { top: box.bottom + 2 }) })
    setListed(true)
    setText(null)
    setAt(value ? -1 : 0)
  }
  function close() {
    setListed(false)
    setText(null)
  }
  function pick(signal: SignalInfo) {
    onPick(signal)
    close()
  }
  function onKey(e: KeyboardEvent) {
    if (!listed) {
      if (e.key !== 'ArrowDown') return
      open()
    } else if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
      const next = Math.min(Math.max(at + (e.key === 'ArrowDown' ? 1 : -1), 0), shown.length - 1)
      setAt(next)
      document.getElementById(`${id}-${next}`)?.scrollIntoView({ block: 'nearest' })
    } else if (e.key === 'Enter') setEntered(true)
    else if (e.key === 'Escape') close()
    else return
    e.preventDefault()
  }

  return (
    <span className="picker">
      <input ref={input} role="combobox" aria-label="Signal" aria-expanded={listed} aria-controls={id} aria-activedescendant={listed && shown[at] ? `${id}-${at}` : undefined}
        autoComplete="off" spellCheck={false} placeholder={value?.name ?? 'Choose a signal'} className={value ? 'chosen' : ''} title={value?.name}
        value={text ?? value?.name ?? ''} onKeyDown={onKey} onBlur={close}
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
          {shown.map(({ signal, group }, i) => (
            <div key={signal.id} id={`${id}-${i}`} role="option" aria-selected={i === at} onClick={() => pick(signal)}>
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
