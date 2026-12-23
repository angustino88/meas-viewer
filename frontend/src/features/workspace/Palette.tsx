import { type KeyboardEvent, useEffect, useMemo, useRef, useState } from 'react'
import { createSearch, useSearchOptions } from '../../shared/search'
import { SearchMenu } from '../../shared/SearchMenu'
import { useHits } from '../../shared/useHits'
import { Icon } from '../../shared/ui'
import type { Source } from './compare'
import { type Item, listingOf, readItem } from './rows'
import { allCommands, run, useLayout } from './shortcuts'
import { useWorkspace } from './store'

const MOST = 60
interface Entry { key: string; label: string; note: string; keys: string[]; run: () => void }

/** Every command and every signal, found by typing. */
export function Palette({ sources }: { sources: Source[] }) {
  const open = useLayout((s) => s.palette)
  const dialog = useRef<HTMLDialogElement>(null)
  useEffect(() => { if (open) dialog.current!.showModal(); else dialog.current!.close() }, [open])
  const close = () => useLayout.setState({ palette: false })
  return (
    <dialog ref={dialog} className="dialog palette" aria-label="Find a command or a signal" onClose={close} onClick={(e) => { if (e.target === e.currentTarget) close() }}>
      {open && <Search sources={sources} close={() => { dialog.current!.close(); close() }} />}
    </dialog>
  )
}

function Search({ sources, close }: { sources: Source[]; close: () => void }) {
  const [text, setText] = useState('')
  const [at, setAt] = useState(0)
  const options = useSearchOptions()
  useEffect(() => setAt(0), [options])
  const commands = useMemo(() => allCommands().filter(([name]) => name !== 'palette').map(([name, c]): Entry => ({ key: name, label: c.label, note: '', keys: c.show.split(' '), run: () => run(name) })), [])
  const { signals, sourceOf } = useMemo(() => ({
    signals: sources.length === 1 ? listingOf(sources[0]!.groups).usable : sources.flatMap((s) => listingOf(s.groups).usable),
    sourceOf: new Map(sources.flatMap((s) => s.groups.map((g) => [g, s] as const))),
  }), [sources])
  const query = useMemo(() => {
    const search = createSearch(text, options)
    const start = options.mode === 'words' ? text.toLowerCase().trim().split(/\s+/)[0] : ''
    const starts = (name: string) => !!start && name.toLowerCase().startsWith(start)
    const read = (x: Item) => {
      const { letter } = sourceOf.get(x.group)!
      const found = readItem(x)
      return letter ? { ...found, context: `Recording ${letter} ${found.context}` } : found
    }
    return { search, starts, read, first: start ? (x: Item) => starts(x.signal.name) : undefined, most: MOST }
  }, [text, options, sourceOf])
  const { hits, busy } = useHits(signals, query)
  const { search } = query
  const found = useMemo(() => {
    const toEntry = ({ signal, group }: Item): Entry => {
      const { recording, letter } = sourceOf.get(group)!
      return {
        key: signal.id, label: signal.name, note: [letter && `Recording ${letter}`, group.name, group.source].filter(Boolean).join(' · '), keys: [],
        run: () => {
          const s = useWorkspace.getState()
          if (s.signals[signal.id]) s.select(signal.id)
          else s.add(signal, group, undefined, recording)
        },
      }
    }
    const both = [...commands.filter((c) => query.search.test({ name: c.label })), ...hits.map(toEntry)]
    return [...both.filter((e) => query.starts(e.label)), ...both.filter((e) => !query.starts(e.label))].slice(0, MOST)
  }, [commands, hits, sourceOf, query])
  // Enter means what is typed now, so it waits for the end of the search.
  const [entered, setEntered] = useState(false)
  useEffect(() => {
    if (!entered || busy) return
    setEntered(false)
    if (found[at]) pick(found[at])
  }, [entered, busy])

  function pick(entry: Entry) {
    close() // first, because the command may open another window
    entry.run()
  }
  function onKey(e: KeyboardEvent) {
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
      const next = Math.min(Math.max(at + (e.key === 'ArrowDown' ? 1 : -1), 0), found.length - 1)
      setAt(next)
      document.getElementById(`palette-${next}`)?.scrollIntoView({ block: 'nearest' })
    } else if (e.key === 'Enter') setEntered(true)
    else return
    e.preventDefault()
  }
  return (
    <div>
      <div className="palette-search">
        <label className="search"><Icon name="search" />
          <input role="combobox" autoFocus aria-label="Command or signal" aria-expanded aria-controls="palette-list" aria-activedescendant={found.length ? `palette-${at}` : undefined} autoComplete="off" spellCheck={false}
            placeholder="Type a command or the name of a signal" value={text} onChange={(e) => { setText(e.target.value); setAt(0); setEntered(false) }} onKeyDown={onKey} />
        </label>
        <SearchMenu />
      </div>
      <div id="palette-list" role="listbox" aria-label="Results">
        {found.map((e, i) => (
          <div key={e.key} id={`palette-${i}`} role="option" aria-selected={i === at} onPointerMove={() => setAt(i)} onClick={() => pick(e)}>
            {!e.keys.length && <Icon name="wave" size={14} />}
            <span className="name">{e.label}</span>
            <span className="muted small">{e.note}</span>
            <span className="keys">{e.keys.map((k) => <kbd key={k}>{k}</kbd>)}</span>
          </div>
        ))}
        {!found.length && !busy && <p className={`empty ${search.error ? 'error-text' : ''}`}>{search.error ?? `Nothing matches “${text}”.`}</p>}
      </div>
    </div>
  )
}
