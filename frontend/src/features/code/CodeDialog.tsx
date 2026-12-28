import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useVirtualizer } from '@tanstack/react-virtual'
import { type FormEvent, useEffect, useMemo, useRef, useState } from 'react'
import { api } from '../../api/client'
import type { CodeVersion } from '../../api/types'
import { formatBytes, formatCount } from '../../shared/format'
import { Dialog, Icon, IconButton, Notice, Spinner } from '../../shared/ui'
import { useAiState } from '../analysis/ai'
import { chooseCode, closeImport, type CodeView, guess, importCode, isZip, MOST_ZIP, nameOf, stopImport, usable, useCode, useImporting, whyNoCode } from './code'

const LIST: CodeView = { show: 'list' }
const count = (n: number, one: string, more = `${one}s`) => `${formatCount(n)} ${n === 1 ? one : more}`

/** The source code of the control units in a workspace, for people who can edit it, and that of the examples for everybody. The assistant can read it, and so can they. `edit`: import and delete */
export function CodeDialog({ space, edit = true, open, onClose, start = LIST }: { space: { id: string; name: string }; edit?: boolean; open: boolean; onClose: () => void; start?: CodeView }) {
  return (
    <Dialog title={`Source code of “${space.name}”`} open={open} onClose={onClose} className="code-dialog">
      <Content space={space.id} edit={edit} start={start} />
    </Dialog>
  )
}

function Content({ space, edit, start }: { space: string; edit: boolean; start: CodeView }) {
  const [view, setView] = useState(start)
  const back = () => setView(LIST)
  return (
    <>
      {view.show !== 'list' && <button type="button" className="link small" onClick={back}><Icon name="back" size={13} /> All versions</button>}
      {view.show === 'list' ? <List space={space} edit={edit} go={setView} />
        : view.show === 'add' ? <Add space={space} files={view.files} done={back} />
          : <Browse key={view.id} view={view} />}
    </>
  )
}

function List({ space, edit, go }: { space: string; edit: boolean; go: (view: CodeView) => void }) {
  const { data, error } = useCode(space)
  const running = useImporting((s) => s.now?.running)
  const why = whyNoCode(useAiState())
  const pick = (folder: boolean) => {
    const input = Object.assign(document.createElement('input'), { type: 'file', webkitdirectory: folder, ...(!folder && { accept: '.zip' }) })
    input.onchange = () => { if (input.files?.length) go({ show: 'add', files: [...input.files] }) }
    input.click()
  }
  return (
    <>
      <p className="muted small">The software of your control units, mostly C and C++. Choose a version when you ask the assistant: it then looks for the reason in the code, and checks the conditions with the recording. Meadas only reads the files as text. It never builds or runs them.</p>
      <p className="muted small">{edit ? 'Only people who can edit this workspace see the code.' : 'This software is invented, and fits to the recordings here. Everyone can read it. Import your own software in a workspace that you can edit.'}</p>
      {why && <Notice tone="warning">{why} You can still {edit ? 'import, search and read' : 'search and read'} the code here.</Notice>}
      {edit && <div className="learned-tools">
        <button type="button" title="The folder with the project, with all folders inside of it" disabled={running} onClick={() => pick(true)}><Icon name="folder" /> Import a folder</button>
        <button type="button" title={`A ZIP file with the project, at most ${MOST_ZIP / 1e6} MB`} disabled={running} onClick={() => pick(false)}><Icon name="upload" /> Import a ZIP file</button>
      </div>}
      <ImportState space={space} />
      {error ? <Notice tone="error">{error.message}</Notice> : !data ? <Spinner label="Loading" /> : !data.length ? <p className="empty">There is no source code yet.</p> : (
        <ul className="knowledge-list">{data.map((x) => <Version key={x.id} space={space} edit={edit} x={x} open={() => go({ show: 'code', id: x.id, name: nameOf(x) })} />)}</ul>
      )}
    </>
  )
}

function Version({ space, edit, x, open }: { space: string; edit: boolean; x: CodeVersion; open: () => void }) {
  const client = useQueryClient()
  const remove = useMutation({
    mutationFn: () => api.removeCode(x.id),
    onSuccess: () => { void client.invalidateQueries({ queryKey: ['code', space] }); void client.invalidateQueries({ queryKey: ['analysis'] }) },
  })
  const skipped = Object.entries(x.skipped)
  return (
    <li>
      <button type="button" className="entry" title="Search and read the code" onClick={open}>
        <b>{x.project}</b> {x.version}
        <span className="muted small block">{[count(x.files, 'file'), count(x.lines, 'line'), count(x.functions, 'function'), formatBytes(x.size_bytes), x.by, new Date(x.created_at).toLocaleDateString('en-GB', { dateStyle: 'medium' })].join(' · ')}</span>
        {skipped.length > 0 && <span className="muted small block">Left out: {skipped.map(([why, n]) => `${formatCount(n)} ${why}`).join(', ')}</span>}
        {remove.error && <span className="error-text small block">{remove.error.message}</span>}
      </button>
      {edit && <IconButton icon="trash" label={`Delete ${nameOf(x)}`} disabled={remove.isPending} onClick={() => { if (confirm(`Delete the source code ${nameOf(x)}? Answers of the assistant stay, but without the code in them.`)) remove.mutate() }} />}
    </li>
  )
}

function ImportState({ space }: { space: string }) {
  const now = useImporting((s) => s.now)
  if (!now || now.space !== space) return null
  return (
    <div className="knowledge-sending" role="status">
      {now.running ? (
        <>
          <progress value={now.sent} max={now.of} />
          <span>{now.sent < now.of ? `Importing ${now.name}: ${formatCount(now.sent)} of ${count(now.of, 'file')}` : `Reading ${now.name}`}{now.waiting && '. Waiting for the connection'}</span>
          <button type="button" onClick={stopImport}>Stop</button>
        </>
      ) : now.error ? <Notice tone="error">{now.error}</Notice> : <span><Icon name="check" size={14} /> {now.name} was imported.</span>}
      {!now.running && <IconButton icon="close" label="Close this message" onClick={closeImport} />}
    </div>
  )
}

function Add({ space, files, done }: { space: string; files: File[]; done: () => void }) {
  const zip = isZip(files)
  const found = useMemo(() => (zip ? { files, others: 0, secret: 0, large: 0 } : usable(files)), [files, zip])
  const [about, setAbout] = useState(() => guess(files))
  const large = zip && files[0]!.size > MOST_ZIP
  const ready = !!about.project.trim() && !!about.version.trim() && found.files.length > 0 && !large
  const submit = (e: FormEvent) => {
    e.preventDefault()
    if (!ready) return
    // The new version is the one that people want to ask about.
    void importCode(space, found.files, { project: about.project.trim(), version: about.version.trim() }).then((x) => { if (x) chooseCode(space, x.id) })
    done()
  }
  const left = [found.others && `${formatCount(found.others)} that are no source files`, found.secret && `${formatCount(found.secret)} that could have passwords or keys in them`, found.large && `${formatCount(found.large)} larger than 2 MB`].filter(Boolean)
  return (
    <form className="code-add" onSubmit={submit}>
      <p>{zip ? <><b>{files[0]!.name}</b>, {formatBytes(files[0]!.size)}</> : <><b>{count(found.files.length, 'source file')}</b>, {formatBytes(found.files.reduce((sum, f) => sum + f.size, 0))}</>}</p>
      {left.length > 0 && <p className="muted small">These stay on your computer: {left.join(', ')}.</p>}
      {!found.files.length && <Notice tone="error">There are no source files in this folder.</Notice>}
      {large && <Notice tone="error">A ZIP file can have {MOST_ZIP / 1e6} MB. Unpack it, and import the folder instead.</Notice>}
      <label>Project<input required maxLength={100} value={about.project} placeholder="Brake control unit" onChange={(e) => setAbout({ ...about, project: e.target.value })} /></label>
      <label>Version<input required maxLength={100} value={about.version} placeholder="2.4.1, or the commit" onChange={(e) => setAbout({ ...about, version: e.target.value })} /></label>
      <p className="muted small">Use the version that was in the vehicle when it was recorded. Otherwise the code says something else than the recording.</p>
      <footer><button type="submit" className="primary" disabled={!ready}>Import</button></footer>
    </form>
  )
}

const MOST_PATHS = 300
const ROW = 19 // px, as .code-line in styles.css
interface Mark { path: string; line: number; end: number }

/** Search and files on the left, and the code on the right */
function Browse({ view }: { view: Extract<CodeView, { show: 'code' }> }) {
  const { id } = view
  const [text, setText] = useState('')
  const [wanted, setWanted] = useState('')
  const [mark, setMark] = useState<Mark | null>(view.path ? { path: view.path, line: view.line ?? 1, end: view.end ?? view.line ?? 0 } : null)
  useEffect(() => { const timer = setTimeout(() => setWanted(text.trim()), 250); return () => clearTimeout(timer) }, [text])
  const paths = useQuery({ queryKey: ['code-paths', id], queryFn: () => api.codePaths(id), staleTime: Infinity })
  const found = useQuery({ queryKey: ['code-search', id, wanted], queryFn: () => api.searchCode(id, wanted), enabled: !!wanted, staleTime: Infinity, placeholderData: keepPreviousData })
  const files = (paths.data ?? []).filter((p) => p.toLowerCase().includes(wanted.toLowerCase()))
  const shown = files.slice(0, wanted ? 20 : MOST_PATHS)
  const error = paths.error ?? (wanted ? found.error : null)
  const places = wanted ? found.data?.places ?? [] : []
  const similar = wanted ? Object.values(found.data?.similar ?? {}).flat() : []
  return (
    <>
      <h3>{view.name}</h3>
      <div className="code-browse">
        <div className="code-find">
          <input type="search" aria-label="Search the code" placeholder="AEB_Status, Aeb_*, 0x501 or a file" value={text} onChange={(e) => setText(e.target.value)} />
          <div className="code-hits">
            {error && <Notice tone="error">{error.message}</Notice>}
            {!paths.data && !error && <Spinner label="Loading" />}
            {similar.length > 0 && <p className="muted small">Not found. These names have the same words: {similar.join(', ')}</p>}
            {places.map((p) => (
              <button key={`${p.path}:${p.line}`} type="button" aria-pressed={mark?.path === p.path && mark.line === p.line} onClick={() => setMark({ path: p.path, line: p.line, end: p.line })}>
                <b>{p.function || p.path.split('/').at(-1)}</b>{p.writes && <span className="tag" title="Something that you look for gets a value here">writes</span>}
                <span className="muted small block">{p.path}:{p.line}</span>
                {p.lines.map((l) => <code key={l.line}>{l.text}</code>)}
              </button>
            ))}
            {!!found.data?.more && wanted && <p className="muted small">and {count(found.data.more, 'more place')}</p>}
            {wanted && found.data && !places.length && !shown.length && <p className="empty">Nothing found.</p>}
            {places.length > 0 && shown.length > 0 && <h4>Files</h4>}
            {shown.map((p) => <button key={p} type="button" className="code-path" aria-pressed={mark?.path === p} onClick={() => setMark({ path: p, line: 1, end: 0 })}>{p}</button>)}
            {files.length > shown.length && <p className="muted small">and {count(files.length - shown.length, 'more file')}</p>}
          </div>
        </div>
        {mark ? <File id={id} mark={mark} /> : <p className="empty">Search for a signal, a function or a message, or choose a file.</p>}
      </div>
    </>
  )
}

function File({ id, mark }: { id: string; mark: Mark }) {
  const { data, error } = useQuery({ queryKey: ['code-file', id, mark.path], queryFn: () => api.codeFile(id, mark.path), staleTime: Infinity })
  const box = useRef<HTMLDivElement>(null)
  const lines = useMemo(() => data?.text.split('\n') ?? [], [data])
  const longest = useMemo(() => lines.reduce((most, x) => Math.max(most, x.length + 3 * x.split('\t').length), 0), [lines])
  const virtual = useVirtualizer({ count: lines.length, getScrollElement: () => box.current, estimateSize: () => ROW, overscan: 20 })
  useEffect(() => { if (lines.length) virtual.scrollToIndex(Math.min(mark.line, lines.length) - 1, { align: mark.end > mark.line ? 'start' : 'center' }) }, [mark, lines, virtual])
  return (
    <div className="code-file">
      <p className="code-name">{mark.path}</p>
      {error ? <Notice tone="error">{error.message}</Notice> : !data && <Spinner label="Loading" />}
      <div ref={box} className="code-text" tabIndex={0} role="region" aria-label={`Code of ${mark.path}`}>
        <div style={{ height: virtual.getTotalSize(), minWidth: `calc(${longest}ch + 80px)` }}>
          {virtual.getVirtualItems().map(({ index, start }) => (
            <div key={index} className={`code-line ${index + 1 >= mark.line && index + 1 <= mark.end ? 'marked' : ''}`} style={{ transform: `translateY(${start}px)` }}><span>{index + 1}</span>{lines[index]}</div>
          ))}
        </div>
      </div>
    </div>
  )
}
