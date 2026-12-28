import { useMutation, useQueryClient } from '@tanstack/react-query'
import { type FormEvent, useMemo, useState } from 'react'
import { api } from '../../api/client'
import type { CodeVersion } from '../../api/types'
import { formatBytes, formatCount } from '../../shared/format'
import { Dialog, Icon, IconButton, Notice, Spinner } from '../../shared/ui'
import { useAiState } from '../analysis/ai'
import { Browse, type Recording } from './Browse'
import { Compare } from './Compare'
import { chooseCode, closeImport, type CodeView, count, guess, importCode, isZip, MOST_ZIP, nameOf, stopImport, usable, useCode, useImporting, versionsBefore, whyNoCode } from './code'

const LIST: CodeView = { show: 'list' }

/** The source code of the control units in a workspace, for people who can edit it, and that of the examples for everybody. The assistant can read it, and so can they. `edit`: import, link and delete. `recording`: the open one, whose values are next to the code */
export function CodeDialog({ space, edit = true, open, onClose, start = LIST, recording }: { space: { id: string; name: string }; edit?: boolean; open: boolean; onClose: () => void; start?: CodeView; recording?: Recording }) {
  return (
    <Dialog title={`Source code of “${space.name}”`} open={open} onClose={onClose} className="code-dialog">
      <Content space={space.id} edit={edit} start={start} recording={recording} />
    </Dialog>
  )
}

function Content({ space, edit, start, recording }: { space: string; edit: boolean; start: CodeView; recording?: Recording }) {
  const [view, setView] = useState(start)
  const [before, setBefore] = useState<CodeView>(LIST) // the comparison that a place was opened from
  const versions = useCode(space).data
  const back = () => { setView(before); setBefore(LIST) }
  return (
    <>
      {view.show !== 'list' && <button type="button" className="link small" onClick={back}><Icon name="back" size={13} /> {before.show === 'compare' ? 'Back to the changes' : 'All versions'}</button>}
      {view.show === 'list' ? <List space={space} edit={edit} go={setView} />
        : view.show === 'add' ? <Add space={space} files={view.files} done={back} />
          : view.show === 'compare' ? (versions ? <Compare view={view} versions={versions} recording={recording} go={(to) => { if (to.show === 'code') setBefore(view); setView(to) }} /> : <Spinner label="Loading" />)
          : <Browse key={view.id} view={view} edit={edit} recording={recording} />}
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
        <ul className="knowledge-list">{data.map((x) => <Version key={x.id} space={space} edit={edit} x={x} open={() => go({ show: 'code', id: x.id, name: nameOf(x) })} compare={versionsBefore(x, data).length ? () => go({ show: 'compare', id: x.id }) : undefined} />)}</ul>
      )}
    </>
  )
}

function Version({ space, edit, x, open, compare }: { space: string; edit: boolean; x: CodeVersion; open: () => void; compare?: () => void }) {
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
      {compare && <button type="button" title="What has changed since another version of this project" onClick={compare}>Compare</button>}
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
