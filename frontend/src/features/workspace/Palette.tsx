import { type KeyboardEvent, useEffect, useMemo, useRef, useState } from 'react'
import { createSearch, useSearchOptions } from '../../shared/search'
import { SearchMenu } from '../../shared/SearchMenu'
import { Icon } from '../../shared/ui'
import { type Source, usable } from './compare'
import { allCommands, run, useLayout } from './shortcuts'
import { useWorkspace } from './store'

const MOST = 60
interface Entry { key: string; label: string; note: string; comment?: string; keys: string[]; run: () => void }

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
  const entries = useMemo(() => {
    const commands = allCommands().filter(([name]) => name !== 'palette').map(([name, c]): Entry => ({ key: name, label: c.label, note: '', keys: c.show.split(' '), run: () => run(name) }))
    const signals = sources.flatMap(({ recording, letter, groups }) => groups.flatMap((group) => group.signals.filter((s) => usable(s, group)).map((signal): Entry => ({
      key: signal.id, label: signal.name, note: [letter && `Recording ${letter}`, group.name, group.source].filter(Boolean).join(' · '), comment: signal.comment, keys: [],
      run: () => {
        const s = useWorkspace.getState()
        if (s.signals[signal.id]) s.select(signal.id)
        else s.add(signal, group, undefined, recording)
      },
    }))))
    return [...commands, ...signals]
  }, [sources])
  const search = useMemo(() => createSearch(text, options), [text, options])
  const found = useMemo(() => {
    const hits = entries.filter((e) => search.test({ name: e.label, context: e.note, comment: e.comment }))
    const first = options.mode === 'words' ? text.toLowerCase().trim().split(/\s+/)[0] : ''
    return (first ? [...hits.filter((e) => e.label.toLowerCase().startsWith(first)), ...hits.filter((e) => !e.label.toLowerCase().startsWith(first))] : hits).slice(0, MOST)
  }, [text, options, search, entries])

  function pick(entry: Entry) {
    close() // first, because the command may open another window
    entry.run()
  }
  function onKey(e: KeyboardEvent) {
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
      const next = Math.min(Math.max(at + (e.key === 'ArrowDown' ? 1 : -1), 0), found.length - 1)
      setAt(next)
      document.getElementById(`palette-${next}`)?.scrollIntoView({ block: 'nearest' })
    } else if (e.key === 'Enter' && found[at]) pick(found[at])
    else return
    e.preventDefault()
  }
  return (
    <div>
      <div className="palette-search">
        <label className="search"><Icon name="search" />
          <input role="combobox" autoFocus aria-label="Command or signal" aria-expanded aria-controls="palette-list" aria-activedescendant={found.length ? `palette-${at}` : undefined} autoComplete="off" spellCheck={false}
            placeholder="Type a command or the name of a signal" value={text} onChange={(e) => { setText(e.target.value); setAt(0) }} onKeyDown={onKey} />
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
        {!found.length && <p className={`empty ${search.error ? 'error-text' : ''}`}>{search.error ?? `Nothing matches “${text}”.`}</p>}
      </div>
    </div>
  )
}
