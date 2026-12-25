import { useQuery } from '@tanstack/react-query'
import { type FormEvent, useEffect, useRef, useState } from 'react'
import { useShallow } from 'zustand/react/shallow'
import { api } from '../../api/client'
import { queryClient } from '../../api/queryClient'
import type { Measurement } from '../../api/types'
import { Dialog, FormatBadge, Icon, IconButton, Notice, Spinner } from '../../shared/ui'
import { readGroups } from './compare'
import { addFiles, closeFile, filesWith, MOST_FILES, NOTHING, openedFiles, type OpenFile, showFile, useOpenFiles } from './openFiles'
import { FileFacts, useOtherRecordings } from './Recordings'
import { hint, run, useLayout } from './shortcuts'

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
  const list = useRef<HTMLDivElement>(null)
  useEffect(() => { void list.current?.querySelector('[aria-selected=true]')?.scrollIntoView({ block: 'nearest', inline: 'nearest' }) }, [shown, files])
  if (!files.length) return null
  const several = files.length > 1
  const missing = [...new Set(lost.panes.flatMap((p) => p.signals.map((s) => s.name)))]
  return (
    <nav className="file-tabs" aria-label="Open files">
      <div className="file-list" role="tablist" ref={list} onWheel={(e) => { if (!e.deltaX) list.current!.scrollLeft += e.deltaY }}>
        <div className={shown ? 'all' : 'all shown'}><button type="button" role="tab" aria-selected={!shown} title="Your open files stay in their tabs" onClick={() => { location.hash = '#/' }}><Icon name="home" size={15} /> All files</button></div>
        {files.map((f) => (
          <div key={f.id} className={f.id === shown ? 'shown' : ''} onPointerEnter={() => { if (f.id !== shown) readAhead(f.id) }}
            onMouseDown={(e) => { if (e.button === 1) e.preventDefault() }} onAuxClick={(e) => { if (e.button === 1) closeFile(f.id) }}>
            <button type="button" role="tab" aria-selected={f.id === shown} title={`${f.filename}\n${hint('nextFile')}\n${hint('lastFile')}`} onClick={() => showFile(f.id)}>
              <FormatBadge format={f.format} /><span className="name">{f.filename}</span>
            </button>
            <IconButton icon="close" label={`Close ${f.filename}. The file is not deleted`} onClick={() => closeFile(f.id)} />
          </div>
        ))}
      </div>
      {shown && <IconButton icon="plus" label={hint('openFiles')} onClick={() => run('openFiles')} />}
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
  const { list, others, found, placeOf } = useOtherRecordings(shown.id, search, (m) => !!now?.some((f) => f.id === m.id))
  const linked = useOpenFiles((s) => s.linked) || !now // the first one that is added here is linked, see addFiles
  const room = MOST_FILES - (now?.length ?? 1)
  function submit(e: FormEvent) {
    e.preventDefault()
    const files = others?.filter((m) => chosen.includes(m.id)) ?? []
    if (!files.length) return
    done()
    addFiles(shown, files)
  }
  return (
    <form className="compare-list" onSubmit={submit}>
      <p>One file is shown at a time, and the tabs above change to another one. {linked ? 'The signals, the time and the panels stay the same.' : 'Every file opens as you have left it. To take the signals and the time along, tick “Same signals and view” there.'}</p>
      <label className="search"><Icon name="search" /><input type="search" placeholder="Search files" aria-label="Search files" value={search} onChange={(e) => setSearch(e.target.value)} /></label>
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
      {found?.length === 0 && <p className="empty">{others!.length ? `No file matches “${search}”.` : 'There is no other recording. Upload one on the page with all files.'}</p>}
      <footer>
        <span className="muted small">{chosen.length >= room ? `Up to ${MOST_FILES} files can be open together.` : 'To draw several files over each other, use “Compare in one graph”.'}</span>
        <button type="submit" className="primary" disabled={!chosen.length}>{chosen.length > 1 ? `Open ${chosen.length} files` : 'Open'}</button>
      </footer>
    </form>
  )
}
