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
  const [text, setText] = useState<string | null>(null) // null: closed
  const [at, setAt] = useState(0)
  const [place, setPlace] = useState<React.CSSProperties>({})
  const input = useRef<HTMLInputElement>(null)
  const id = useId()
  const plotted = useWorkspace((s) => s.signals)

  const query = useMemo(() => ({
    search: createSearch(text ?? '', { mode: 'words', matchCase: false, comments: false }), read: readItem, first: (x: Item) => !!plotted[x.signal.id], most: MOST,
  }), [text, plotted])
  const { hits: shown, count, busy } = useHits(text === null ? NONE : listingOf(groups).usable, query)
  // Enter means what is typed now, so it waits for the end of the search.
  const [entered, setEntered] = useState(false)
  useEffect(() => {
    if (!entered || busy) return
    setEntered(false)
    if (shown[at]) pick(shown[at].signal)
  }, [entered, busy])

  function open() {
    const box = input.current!.getBoundingClientRect()
    // The panel is at the bottom of the window, so there is often only room above.
    setPlace({ left: box.left, minWidth: box.width, ...(innerHeight - box.bottom < HEIGHT ? { bottom: innerHeight - box.top + 2 } : { top: box.bottom + 2 }) })
    setText('')
    setAt(0)
  }
  function pick(signal: SignalInfo) {
    onPick(signal)
    setText(null)
  }
  function onKey(e: KeyboardEvent) {
    if (text === null) {
      if (e.key !== 'ArrowDown') return
      open()
    } else if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
      const next = Math.min(Math.max(at + (e.key === 'ArrowDown' ? 1 : -1), 0), shown.length - 1)
      setAt(next)
      document.getElementById(`${id}-${next}`)?.scrollIntoView({ block: 'nearest' })
    } else if (e.key === 'Enter') setEntered(true)
    else if (e.key === 'Escape') setText(null)
    else return
    e.preventDefault()
  }

  return (
    <span className="picker">
      <input ref={input} role="combobox" aria-label="Signal" aria-expanded={text !== null} aria-controls={id} aria-activedescendant={text !== null && shown.length ? `${id}-${at}` : undefined}
        autoComplete="off" spellCheck={false} placeholder={value?.name ?? 'Choose a signal'} className={value ? 'chosen' : ''} title={value?.name}
        value={text ?? value?.name ?? ''} onFocus={open} onClick={() => { if (text === null) open() }} onBlur={() => setText(null)} onKeyDown={onKey}
        onChange={(e) => { setText(e.target.value); setAt(0); setEntered(false) }} />
      {text !== null && (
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
