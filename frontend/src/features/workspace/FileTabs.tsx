import { useQuery } from '@tanstack/react-query'
import { type FormEvent, type KeyboardEvent, useEffect, useMemo, useRef, useState } from 'react'
import { useShallow } from 'zustand/react/shallow'
import { api } from '../../api/client'
import { queryClient } from '../../api/queryClient'
import type { Measurement } from '../../api/types'
import { Popup } from '../../shared/Popup'
import { Dialog, FormatBadge, Icon, IconButton, Notice, Spinner } from '../../shared/ui'
import { readGroups } from './compare'
import { addFiles, closeFile, filesWith, MOST_FILES, NOTHING, openedFiles, type OpenFile, showFile, useOpenFiles } from './openFiles'
import { FileFacts, useOtherRecordings } from './Recordings'
import { hint, run, useLayout } from './shortcuts'
import { tabNames } from './tabNames'

/** So that the file is there at once after the click. */
const readAhead = (id: string) => {
  void queryClient.prefetchQuery({ queryKey: ['measurement', id], queryFn: () => api.open(id), staleTime: Infinity })
  readGroups(id).catch(() => {}) // the page says it when it is opened
}

/** The page with all files, and every file that is open. They stay while the page below changes. `shown` is null on the page with all files. */
export function FileTabs({ shown }: { shown: string | null }) {
  const opened = useOpenFiles(useShallow((s) => openedFiles(s)))
  const name = useQuery<Measurement>({ queryKey: ['measurement', shown], queryFn: () => api.open(shown!), enabled: false }).data // the page below asks for it
  // Who comes by a link has no tab until the file is there.
  const files: OpenFile[] = shown && !opened.some((f) => f.id === shown) ? [...opened, { id: shown, filename: name?.filename ?? 'Opening', format: name?.format ?? 'mf4' }] : opened
  const { linked, lost } = useOpenFiles()
  const names = useMemo(() => tabNames(files.map((f) => f.filename)), [files.map((f) => f.filename).join('\n')])
  // With many of one kind, each tab would say the same again. The shown file has it next to its name.
  const badges = names.every((n, i) => n === files[i]!.filename) || files.some((f) => f.format !== files[0]!.format)
  const list = useRef<HTMLDivElement>(null)
  useEffect(() => { void list.current?.querySelector('[aria-selected=true]')?.scrollIntoView({ block: 'nearest', inline: 'nearest' }) }, [shown, files])
  if (!files.length) return null
  const several = files.length > 1
  const missing = [...new Set(lost.panes.flatMap((p) => p.signals.map((s) => s.name)))]
  return (
    <nav className="file-tabs" aria-label="Open files">
      <div className="file-list" role="tablist" ref={list} onWheel={(e) => { if (!e.deltaX) list.current!.scrollLeft += e.deltaY }}>
        <div className={shown ? 'all' : 'all shown'}><button type="button" role="tab" aria-selected={!shown} title="Your open files stay in their tabs" onClick={() => { location.hash = '#/' }}><Icon name="home" size={15} /> All files</button></div>
        {files.map((f, i) => (
          <div key={f.id} className={f.id === shown ? 'shown' : ''} onPointerEnter={() => { if (f.id !== shown) readAhead(f.id) }}
            onMouseDown={(e) => { if (e.button === 1) e.preventDefault() }} onAuxClick={(e) => { if (e.button === 1) closeFile(f.id) }}>
            <button type="button" role="tab" aria-selected={f.id === shown} aria-label={f.filename} title={`${f.filename}\n${hint('nextFile')}\n${hint('lastFile')}`} onClick={() => showFile(f.id)}>
              {badges && <FormatBadge format={f.format} />}<span className="name">{names[i]}</span>
            </button>
            <IconButton icon="close" label={`Close ${f.filename}. The file is not deleted`} onClick={() => closeFile(f.id)} />
          </div>
        ))}
      </div>
      {shown && <IconButton icon="plus" label={hint('openFiles')} onClick={() => run('openFiles')} />}
      {several && <AllOpen files={files} shown={shown} />}
      <span className="spacer" />
      {shown && several && linked && missing.length > 0 && (
        <span className="missing" title={`Not in this file: ${missing.join(', ')}.\nThey come back with the next file that has them.`}><Icon name="warning" size={14} /> {missing.length === 1 ? `${missing[0]} is` : `${missing.length} signals are`} not in this file</span>
      )}
      {shown && several && <label className="inline" title="Signals, lanes, colors, limits, time, probes and panels go along to the other files. Without it, every file opens as you left it.">
        <input type="checkbox" checked={linked} onChange={(e) => useOpenFiles.setState({ linked: e.target.checked, lost: NOTHING })} /> Same signals and view
      </label>}
    </nav>
  )
}

/** All open files with their whole names, for when there are more tabs than fit. */
function AllOpen({ files, shown }: { files: OpenFile[]; shown: string | null }) {
  const [open, setOpen] = useState(false)
  const at = files.findIndex((f) => f.id === shown) + 1
  return (
    <Popup open={open} onClose={() => setOpen(false)} width={440} button={
      <button type="button" className="count" aria-expanded={open} title="List of all open files" onClick={() => setOpen(!open)}>{at ? `${at} / ${files.length}` : `${files.length} files`} <Icon name="down" size={14} /></button>
    }>
      <OpenList files={files} shown={shown} close={() => setOpen(false)} />
    </Popup>
  )
}

function OpenList({ files, shown, close }: { files: OpenFile[]; shown: string | null; close: () => void }) {
  const [search, setSearch] = useState('')
  const words = search.toLowerCase().split(/\s+/).filter(Boolean)
  const found = files.map((f, i) => ({ ...f, no: i + 1 })).filter((f) => words.every((w) => f.filename.toLowerCase().includes(w)))
  const [at, setAt] = useState(Math.max(files.findIndex((f) => f.id === shown), 0))
  useEffect(() => { document.getElementById(`open-file-${at}`)?.scrollIntoView({ block: 'nearest' }) }, [at])
  function pick(id: string) {
    close()
    showFile(id)
  }
  function onKey(e: KeyboardEvent) {
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') setAt(Math.max(Math.min(at + (e.key === 'ArrowDown' ? 1 : -1), found.length - 1), 0))
    else if (e.key === 'Enter') { if (found[at]) pick(found[at].id) }
    else return
    e.preventDefault()
  }
  return (
    <div className="open-list">
      <label className="search"><Icon name="search" />
        <input type="search" role="combobox" autoFocus placeholder="Search open files" aria-label="Search open files" aria-expanded aria-controls="open-files" aria-activedescendant={found.length ? `open-file-${at}` : undefined} autoComplete="off" spellCheck={false}
          value={search} onChange={(e) => { setSearch(e.target.value); setAt(0) }} onKeyDown={onKey} />
      </label>
      <div id="open-files" role="listbox" aria-label="Open files">
        {found.map((f, i) => (
          <div key={f.id} id={`open-file-${i}`} role="option" aria-selected={i === at} className={f.id === shown ? 'shown' : ''} onPointerMove={() => setAt(i)} onPointerEnter={() => { if (f.id !== shown) readAhead(f.id) }} onClick={() => pick(f.id)}>
            <span className="muted no">{f.no}</span><FormatBadge format={f.format} /><span className="name">{f.filename}</span>{f.id === shown && <Icon name="check" />}
          </div>
        ))}
      </div>
      {!found.length && <p className="empty">No open file matches “{search}”.</p>}
    </div>
  )
}

/** Chooses files to open next to the shown one. */
export function OpenFilesDialog({ shown }: { shown: Measurement }) {
  const open = useLayout((s) => s.opening)
  const close = () => useLayout.setState({ opening: false })
  return <Dialog title="Open more files" open={open} onClose={close} className="compare-dialog"><Choose shown={shown} done={close} /></Dialog>
}

function Choose({ shown, done }: { shown: Measurement; done: () => void }) {
  const [search, setSearch] = useState('')
  const [chosen, setChosen] = useState<string[]>([])
  const now = useOpenFiles((s) => (filesWith(shown.id, s).length ? s.files : null))
  const { list, others, found, placeOf, bar, none } = useOtherRecordings(shown.id, search, (m) => !!now?.some((f) => f.id === m.id))
  const [linked, setLinked] = useState(useOpenFiles.getState().linked && !!now)
  const room = MOST_FILES - (now?.length ?? 1)
  function submit(e: FormEvent) {
    e.preventDefault()
    const files = others?.filter((m) => chosen.includes(m.id)) ?? []
    if (!files.length) return
    done()
    addFiles(shown, files, linked)
  }
  return (
    <form className="compare-list" onSubmit={submit}>
      <p>Each file opens in its own tab, and one is shown at a time. To show several files in one graph, use Compare.</p>
      <label className="search"><Icon name="search" /><input type="search" placeholder="Search files" aria-label="Search files" value={search} onChange={(e) => setSearch(e.target.value)} /></label>
      {bar}
      {list.error && <Notice tone="error">{list.error.message}</Notice>}
      {!list.data && !list.error && <Spinner label="Loading files" />}
      <ul>
        {found?.map((m) => {
          const on = chosen.includes(m.id)
          return (
            <li key={m.id}>
              <label className="file-choice">
                <input type="checkbox" checked={on} disabled={!on && chosen.length >= room} onChange={() => setChosen(on ? chosen.filter((x) => x !== m.id) : [...chosen, m.id])} />
                <FileFacts m={m} place={placeOf(m)} />
              </label>
            </li>
          )
        })}
      </ul>
      {found?.length === 0 && <p className="empty">{others!.length ? none : 'There is no other recording. Upload one on the page with all files.'}</p>}
      <footer>
        <label className="inline" title="Signals, lanes, colors, limits, time, probes and panels go along to the other files. Without it, every file opens as you left it."><input type="checkbox" checked={linked} onChange={(e) => setLinked(e.target.checked)} /> Same signals and view</label>
        {chosen.length >= room && <span className="muted small">Up to {MOST_FILES} files can be open.</span>}
        <button type="submit" className="primary" disabled={!chosen.length}>{chosen.length > 1 ? `Open ${chosen.length} files` : 'Open'}</button>
      </footer>
    </form>
  )
}
