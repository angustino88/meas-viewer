import { useMutation, useQueryClient } from '@tanstack/react-query'
import { type FormEvent, useEffect, useMemo, useRef, useState } from 'react'
import { api } from '../../api/client'
import type { CodeVersion } from '../../api/types'
import { formatBytes, formatCount } from '../../shared/format'
import { Dialog, Icon, IconButton, Notice, Spinner } from '../../shared/ui'
import { useAiState } from '../analysis/ai'
import { canEdit, useSpaces } from '../spaces/spaces'
import { Browse, type Recording } from './Browse'
import { Compare } from './Compare'
import { Repository } from './Repository'
import { services, useHosts } from './folders'
import { bringCode, byProject, chooseCode, closeImport, type CodeView, count, guess, importCode, isZip, type Kept, keptPlaces, MOST_ZIP, nameIn, nameOf, projectOf, putBeside, showing, stopImport, usable, useCode, useElsewhere, useImporting, versionsBefore, whyNoCode } from './code'

const LIST: CodeView = { show: 'list' }

/** The source code of the control units in a workspace, for people who can edit it, and that of the examples for everybody. The assistant can read it, and so can they. `edit`: import, link and delete. `recording`: the open one, whose values are next to the code */
export function CodeDialog({ space, edit = true, open, onClose, start = LIST, recording }: { space: { id: string; name: string }; edit?: boolean; open: boolean; onClose: () => void; start?: CodeView; recording?: Recording }) {
  return (
    <Dialog title={`Source code of “${space.name}”`} open={open} onClose={onClose} className="code-dialog" actions={<span className="code-full">
      {recording && <IconButton icon="sidebar" className="to-side" label="Show it next to the graph" onClick={() => putBeside(true)} />}
      {document.fullscreenEnabled && <FullScreen />}
    </span>}>
      <Content space={space.id} name={space.name} edit={edit} start={start} recording={recording} />
    </Dialog>
  )
}

/** The window on the whole screen, for more code at once. Esc ends it, and does not close the window. */
function FullScreen() {
  const button = useRef<HTMLSpanElement>(null)
  const [on, setOn] = useState(false)
  useEffect(() => {
    const window = button.current!.closest('dialog > div') // a dialog itself cannot be on the whole screen
    const isOn = () => document.fullscreenElement === window
    const changed = () => setOn(isOn())
    document.addEventListener('fullscreenchange', changed)
    return () => { document.removeEventListener('fullscreenchange', changed); if (isOn()) void document.exitFullscreen() } // when it closes, for example to show a signal in the graph
  }, [])
  return (
    <span ref={button}>
      <IconButton icon={on ? 'small' : 'full'} label={on ? 'Leave the full screen (Esc)' : 'Full screen'} onClick={(e) => { if (on) void document.exitFullscreen(); else void e.currentTarget.closest('dialog > div')!.requestFullscreen() }} />
    </span>
  )
}

export function Content({ space, name, edit, start = LIST, recording }: { space: string; name: string; edit: boolean; start?: CodeView; recording?: Recording }) {
  const [last] = useState(() => (start.show === 'last' ? keptPlaces.get(space) : undefined))
  const [view, setView] = useState(start.show === 'last' ? last?.view ?? LIST : start)
  const [before, setBefore] = useState<CodeView>(last?.before ?? LIST) // the comparison that a place was opened from
  const versions = useCode(space).data
  const back = () => { if (before.show === 'list') keptPlaces.delete(space); setView(before); setBefore(LIST) }
  const place = useMemo((): Kept => (last?.view === view ? last : { view, before }), [view])
  useEffect(() => { showing.view = view; if (view.show === 'code' || view.show === 'compare') keptPlaces.set(space, place) }, [space, view, place])
  // Somebody can have deleted the version meanwhile.
  useEffect(() => { if (last && last.view === view && 'id' in view && versions && !versions.some((x) => x.id === view.id)) back() }, [versions])
  return (
    <>
      {view.show !== 'list' && <button type="button" className="link small" onClick={back}><Icon name="back" size={13} /> {before.show === 'compare' ? 'Back to the changes' : 'All versions'}</button>}
      {view.show === 'list' ? <List space={space} name={name} edit={edit} go={setView} />
        : view.show === 'add' ? <Add space={space} files={view.files} done={back} />
        : view.show === 'repository' ? <Repository space={space} done={back} />
          : view.show === 'compare' ? (versions ? <Compare view={view} versions={versions} recording={recording} go={(to) => { if (to.show === 'code') setBefore(view); setView(to) }} /> : <Spinner label="Loading" />)
          : view.show === 'code' && <Browse key={view.id} view={view} edit={!!versions?.find((x) => x.id === view.id)?.can_edit} recording={recording} place={place} />}
    </>
  )
}

function List({ space, name, edit, go }: { space: string; name: string; edit: boolean; go: (view: CodeView) => void }) {
  const { data, error } = useCode(space)
  const others = useElsewhere(space, edit).data ?? []
  const bring = useMutation({ mutationFn: (x: CodeVersion) => bringCode(x, { id: space, name }) })
  const running = useImporting((s) => s.now?.running)
  const why = whyNoCode(useAiState())
  const hosts = useHosts(edit).data?.hosts ?? []
  const pick = (folder: boolean) => {
    const input = Object.assign(document.createElement('input'), { type: 'file', webkitdirectory: folder, ...(!folder && { accept: '.zip' }) })
    input.onchange = () => { if (input.files?.length) go({ show: 'add', files: [...input.files] }) }
    input.click()
  }
  return (
    <>
      <p className="muted small">The software of your control units, mostly C and C++. Choose a version when you ask the assistant: it then looks for the reason in the code, and checks the conditions with the recording. Meadas only reads the files as text. It never builds or runs them.</p>
      <p className="muted small">{edit ? 'Only people who can edit this workspace see the code, and those who can edit a workspace that it is shared with.' : 'This software is invented, and fits to the recordings here. Everyone can read it. Import your own software in a workspace that you can edit.'}</p>
      {why && <Notice tone="warning">{why} You can still {edit ? 'import, search and read' : 'search and read'} the code here.</Notice>}
      {edit && <div className="learned-tools">
        <button type="button" title="The folder with the project, with all folders inside of it" disabled={running} onClick={() => pick(true)}><Icon name="folderIn" /> Import a folder</button>
        <button type="button" title={`A ZIP file with the project, at most ${MOST_ZIP / 1e6} MB`} disabled={running} onClick={() => pick(false)}><Icon name="zip" /> Import a ZIP file</button>
        {hosts.length > 0 && <button type="button" title="The address of a repository. You choose the folders that you need" disabled={running} onClick={() => go({ show: 'repository' })}><Icon name="branch" /> Import from {services(hosts)}</button>}
        {others.length > 0 && <select aria-label="Use from another workspace" title="It is there already, so there is no second import" value="" disabled={bring.isPending} onChange={(e) => bring.mutate(others.find((x) => x.id === e.target.value)!)}>
          <option value="" disabled>Use from another workspace</option>
          {others.map((x) => <option key={x.id} value={x.id}>{nameIn(x, space)}</option>)}
        </select>}
      </div>}
      {bring.error && <Notice tone="error">{bring.error.message}</Notice>}
      <ImportState space={space} />
      {error ? <Notice tone="error">{error.message}</Notice> : !data ? <Spinner label="Loading" /> : !data.length ? <p className="empty">There is no source code yet.</p> : (
        byProject(data).map((some) => (
          <section key={projectOf(some[0]!)} className="code-project">
            <Project space={space} edit={edit} x={some[0]!} />
            <ul className="knowledge-list">{some.map((x) => <Version key={x.id} space={space} x={x} open={() => go({ show: 'code', id: x.id, name: nameOf(x) })} compare={versionsBefore(x, data).length ? () => go({ show: 'compare', id: x.id }) : undefined} />)}</ul>
          </section>
        ))
      )}
    </>
  )
}

/** The name of a project, and the workspaces that use it. `x`: one of its versions */
function Project({ space, edit, x }: { space: string; edit: boolean; x: CodeVersion }) {
  const client = useQueryClient()
  const [choosing, setChoosing] = useState(false)
  const done = () => { setChoosing(false); void client.invalidateQueries({ queryKey: ['code'] }); void client.invalidateQueries({ queryKey: ['analysis'] }) }
  const share = useMutation({ mutationFn: (w: string) => api.shareCode(x.id, w), onSuccess: done })
  const stop = useMutation({ mutationFn: (w: string) => api.unshareCode(x.id, w), onSuccess: done })
  const others = (useSpaces().data ?? []).filter((w) => canEdit(w) && w.id !== x.home.id && !x.shared_with.some((s) => s.id === w.id))
  const busy = share.isPending || stop.isPending, error = share.error ?? stop.error
  const here = x.home.id === space
  const [renaming, setRenaming] = useState(false)
  return (
    <>
      <div className="code-project-head">
        {renaming ? <Rename x={x} what="project" done={() => setRenaming(false)} /> : <h3>{x.project}</h3>}
        {here && x.can_edit && !renaming && <IconButton icon="edit" label={`Rename the project ${x.project}`} onClick={() => setRenaming(true)} />}
        {!here && <span className="muted small">from the workspace “{x.home.name}”</span>}
        {here && x.can_edit && !choosing && <button type="button" title="Use it in another workspace too, without a second import" onClick={() => setChoosing(true)}><Icon name="share" size={14} /> Share</button>}
        {!here && edit && <button type="button" disabled={busy} title="The code stays in its own workspace" onClick={() => { if (confirm(`Stop using ${x.project} in this workspace? The people here can then no longer read its code. Answers of the assistant stay, but without the code in them.`)) stop.mutate(space) }}>Stop using it here</button>}
      </div>
      {here && x.shared_with.length > 0 && <ul className="code-shares" aria-label={`Workspaces that also use ${x.project}`}>{x.shared_with.map((w) => (
        <li key={w.id}>Also in <b>{w.name}</b><IconButton icon="close" label={`Stop sharing with ${w.name}`} disabled={busy} onClick={() => { if (confirm(`Stop sharing ${x.project} with “${w.name}”? The people there can then no longer read its code. Answers of the assistant stay, but without the code in them.`)) stop.mutate(w.id) }} /></li>
      ))}</ul>}
      {choosing && (
        <div className="code-share">
          {others.length ? <label>Share with <select autoFocus defaultValue="" disabled={busy} onChange={(e) => share.mutate(e.target.value)}><option value="" disabled>Choose a workspace</option>{others.map((w) => <option key={w.id} value={w.id}>{w.name}</option>)}</select></label>
            : <span>There is no other workspace that you can edit.</span>}
          <button type="button" onClick={() => setChoosing(false)}>Cancel</button>
          <p className="muted small">Everybody who can edit that workspace can then read all versions of this project, also those that you import later. They cannot change or delete them.</p>
        </div>
      )}
      {error && <Notice tone="error">{error.message}</Notice>}
    </>
  )
}

function Version({ space, x, open, compare }: { space: string; x: CodeVersion; open: () => void; compare?: () => void }) {
  const client = useQueryClient()
  const remove = useMutation({
    mutationFn: () => api.removeCode(x.id),
    onSuccess: () => { void client.invalidateQueries({ queryKey: ['code'] }); void client.invalidateQueries({ queryKey: ['analysis'] }) },
  })
  const skipped = Object.entries(x.skipped)
  const [renaming, setRenaming] = useState(false)
  const change = x.can_edit && x.home.id === space
  if (renaming) return <li><Rename x={x} what="version" done={() => setRenaming(false)} /></li>
  return (
    <li>
      <button type="button" className="entry" title="Search and read the code" onClick={open}>
        <b>{nameOf(x)}</b>
        <span className="muted small block">{[count(x.files, 'file'), count(x.lines, 'line'), count(x.functions, 'function'), formatBytes(x.size_bytes), x.by, new Date(x.created_at).toLocaleDateString('en-GB', { dateStyle: 'medium' })].join(' · ')}</span>
        {skipped.length > 0 && <span className="muted small block">Left out: {skipped.map(([why, n]) => `${formatCount(n)} ${why}`).join(', ')}</span>}
        {remove.error && <span className="error-text small block">{remove.error.message}</span>}
      </button>
      {compare && <button type="button" title="What has changed since another version of this project" onClick={compare}>Compare</button>}
      {change && <IconButton icon="edit" label={`Rename the version ${nameOf(x)}`} onClick={() => setRenaming(true)} />}
      {change && <IconButton icon="trash" label={`Delete ${nameOf(x)}`} disabled={remove.isPending} onClick={() => { if (confirm(`Delete the source code ${nameOf(x)}?${x.shared_with.length ? ` It is also used in ${x.shared_with.map((w) => w.name).join(', ')}.` : ''} Answers of the assistant stay, but without the code in them.`)) remove.mutate() }} />}
    </li>
  )
}

/** In place of the name. A project gets the new one in all of its versions. */
function Rename({ x, what, done }: { x: CodeVersion; what: 'project' | 'version'; done: () => void }) {
  const client = useQueryClient()
  const [name, setName] = useState(x[what])
  const save = useMutation({
    mutationFn: () => api.renameCode(x.id, { project: x.project, version: x.version, [what]: name.trim() }),
    onSuccess: async () => { await client.invalidateQueries({ queryKey: ['code'] }); done() },
  })
  const submit = (e: FormEvent) => { e.preventDefault(); if (name.trim() === x[what]) done(); else if (name.trim() && !save.isPending) save.mutate() }
  return (
    <form className="code-rename" onSubmit={submit} onKeyDown={(e) => { if (e.key === 'Escape') { e.preventDefault(); done() } }}>
      <input autoFocus aria-label={what === 'project' ? `New name of the project ${x.project}` : `New name of the version ${x.version}`} maxLength={100} value={name} onFocus={(e) => e.target.select()} onChange={(e) => setName(e.target.value)} />
      <button type="submit" className="primary" disabled={!name.trim() || save.isPending}>Rename</button>
      <button type="button" onClick={done}>Cancel</button>
      {save.error && <span className="error-text small">{save.error.message}</span>}
    </form>
  )
}

/** How far the import is. Also on the page with all files */
export function ImportState({ space }: { space: string }) {
  const now = useImporting((s) => s.now)
  if (!now || now.space !== space) return null
  return (
    <div className="knowledge-sending" role="status">
      {now.running ? (
        <>
          {now.from ? <progress /> : <progress value={now.sent} max={now.of} />}
          <span>{now.from ? `Importing the source code ${now.name} from ${now.from}` : now.sent < now.of ? `Importing the source code ${now.name}: ${formatCount(now.sent)} of ${count(now.of, 'file')}` : `Reading ${now.name}`}{now.waiting && '. Waiting for the connection'}</span>
          <button type="button" onClick={stopImport}>Stop</button>
        </>
      ) : now.error ? <Notice tone="error">{now.error}</Notice> : <span><Icon name="check" size={14} /> The source code {now.name} was imported.</span>}
      {!now.running && <IconButton icon="close" label="Close this message" onClick={closeImport} />}
    </div>
  )
}

function Add({ space, files, done }: { space: string; files: File[]; done: () => void }) {
  const zip = isZip(files)
  const found = useMemo(() => (zip ? { files, others: 0, secret: 0, large: 0 } : usable(files)), [files, zip])
  const [about, setAbout] = useState(() => guess(files))
  const large = zip && files[0]!.size > MOST_ZIP
  const running = useImporting((s) => s.now?.running)
  const ready = !running && !!about.project.trim() && !!about.version.trim() && found.files.length > 0 && !large
  const submit = (e: FormEvent) => {
    e.preventDefault()
    if (!ready) return
    // The new version is the one that people want to ask about.
    void importCode(space, found.files, { project: about.project.trim(), version: about.version.trim() }).then((x) => { if (x) chooseCode(space, x) })
    done()
  }
  const left = [found.others && `${formatCount(found.others)} that are no source files`, found.secret && `${formatCount(found.secret)} that could have passwords or keys in them`, found.large && `${formatCount(found.large)} larger than 2 MB`].filter(Boolean)
  return (
    <form className="code-add" onSubmit={submit}>
      <p>{zip ? <><b>{files[0]!.name}</b>, {formatBytes(files[0]!.size)}</> : <><b>{count(found.files.length, 'source file')}</b>, {formatBytes(found.files.reduce((sum, f) => sum + f.size, 0))}</>}</p>
      {left.length > 0 && <p className="muted small">These stay on your computer: {left.join(', ')}.</p>}
      {!found.files.length && <Notice tone="error">There are no source files in this folder.</Notice>}
      {running && <Notice tone="warning">Another version is being imported. Wait until it is finished.</Notice>}
      {large && <Notice tone="error">A ZIP file can have {MOST_ZIP / 1e6} MB. Unpack it, and import the folder instead.</Notice>}
      <label>Project<input required maxLength={100} value={about.project} placeholder="Brake control unit" onChange={(e) => setAbout({ ...about, project: e.target.value })} /></label>
      <label>Version<input required maxLength={100} value={about.version} placeholder="2.4.1, or the commit" onChange={(e) => setAbout({ ...about, version: e.target.value })} /></label>
      <p className="muted small">Use the version that was in the vehicle when it was recorded. Otherwise the code says something else than the recording.</p>
      <footer><button type="submit" className="primary" disabled={!ready}>Import</button></footer>
    </form>
  )
}
