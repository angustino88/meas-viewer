import { useMutation } from '@tanstack/react-query'
import { type FormEvent, useEffect, useMemo, useRef, useState } from 'react'
import { api } from '../../api/client'
import type { CodeRepository } from '../../api/types'
import { formatCount } from '../../shared/format'
import { Icon, IconButton, Notice, Spinner } from '../../shared/ui'
import { chooseCode, count, importRepository, useImporting } from './code'
import { above, around, type Chosen, depthOf, filesBelow, nameOfFolder, serviceOf, services, shown, toggle, useHosts } from './folders'

const MOST_FILES = 50_000 // of a version, as on the server
const MOST_ROWS = 500

/** Imports some folders of a repository on GitHub or Bitbucket: first its address, then its folders */
export function Repository({ space, done }: { space: string; done: () => void }) {
  const hosts = useHosts(true).data?.hosts ?? []
  const [from, setFrom] = useState({ address: '', ref: '', token: '' })
  const [found, setFound] = useState<CodeRepository | null>(null)
  const control = useRef(new AbortController())
  useEffect(() => () => control.current.abort(), [])
  const read = useMutation({
    mutationFn: () => { control.current = new AbortController(); return api.codeFolders(space, from, control.current.signal) },
    onSuccess: setFound,
  })
  if (found) return <Choose space={space} x={found} token={from.token} change={() => setFound(null)} done={done} />
  const set = (some: Partial<typeof from>) => setFrom({ ...from, ...some })
  const submit = (e: FormEvent) => { e.preventDefault(); if (!read.isPending) read.mutate() }
  return (
    <form className="code-add" onSubmit={submit}>
      <label>Address of the repository<input required autoFocus maxLength={2000} value={from.address} placeholder={`https://${hosts[0] ?? 'github.com'}/owner/name`} onChange={(e) => set({ address: e.target.value })} /></label>
      <p className="muted small">It can also be the link of a folder or a branch, as the browser shows it.</p>
      <label>Branch, tag or commit<input maxLength={300} value={from.ref} placeholder="The usual branch" onChange={(e) => set({ ref: e.target.value })} /></label>
      <label>Token, for a private repository<input type="password" autoComplete="off" maxLength={4000} value={from.token} onChange={(e) => set({ token: e.target.value })} /></label>
      <p className="muted small">The token only needs the right to read the contents of the repository. Meadas uses it for this import, and does not keep it.</p>
      {read.error && <Notice tone="error">{read.error.message}</Notice>}
      {read.isPending && <Spinner label={`Reading the folders from ${from.address ? serviceOf(from.address) : services(hosts)}`} />}
      <footer><button type="submit" className="primary" disabled={read.isPending || !from.address.trim()}>Show the folders</button></footer>
    </form>
  )
}

function Choose({ space, x, token, change, done }: { space: string; x: CodeRepository; token: string; change: () => void; done: () => void }) {
  // The folder of the link, with all that is in it
  const [chosen, setChosen] = useState<Chosen>(() => (x.folder ? toggle(x.folders, new Set(), x.folder) : new Set()))
  const [project, setProject] = useState<string | null>(null) // null: as suggested
  const [version, setVersion] = useState(x.version)
  const running = useImporting((s) => s.now?.running)
  const files = useMemo(() => filesBelow(x.folders, chosen).get('') ?? 0, [x, chosen])
  const name = project ?? ((nameOfFolder(around(chosen)) || x.project).slice(0, 100))
  const ready = !running && files > 0 && files <= MOST_FILES && !!name.trim() && !!version.trim()
  const submit = (e: FormEvent) => {
    e.preventDefault()
    if (!ready) return
    void importRepository(space, { address: x.address, commit: x.commit, folders: [...chosen], token }, { project: name.trim(), version: version.trim() }).then((v) => { if (v) chooseCode(space, v.id) })
    done()
  }
  return (
    <form className="code-add code-repository" onSubmit={submit}>
      <p><b>{x.address.replace(/^https:\/\//, '')}</b>, {x.ref === x.commit ? 'commit' : x.ref} <span className="muted" title={x.commit}>{x.commit.slice(0, 8)}</span> <button type="button" className="link small" onClick={change}>Change</button></p>
      <Tree x={x} chosen={chosen} choose={setChosen} />
      <p role="status">{files ? <><b>{count(files, 'source file')}</b> chosen</> : 'Tick the folders that belong to your control unit. Folders with shared headers help too.'}</p>
      {files > MOST_FILES && <Notice tone="error">A version can have {formatCount(MOST_FILES)} files. Choose fewer folders.</Notice>}
      {x.others.length > 0 && <p className="muted small">These folders are repositories of their own (submodules), and are not loaded: {x.others.slice(0, 5).join(', ')}{x.others.length > 5 && ` and ${x.others.length - 5} more`}.</p>}
      {running && <Notice tone="warning">Another version is being imported. Wait until it is finished.</Notice>}
      <label>Project<input required maxLength={100} value={name} onChange={(e) => setProject(e.target.value)} /></label>
      <label>Version<input required maxLength={100} value={version} onChange={(e) => setVersion(e.target.value)} /></label>
      <p className="muted small">Use the version that was in the vehicle when it was recorded. Otherwise the code says something else than the recording.</p>
      <footer><button type="submit" className="primary" disabled={!ready}>Import</button></footer>
    </form>
  )
}

function Tree({ x, chosen, choose }: { x: CodeRepository; chosen: Chosen; choose: (to: Chosen) => void }) {
  const [open, setOpen] = useState<Chosen>(() => new Set(['', ...(x.folder ? above(x.folder) : [])]))
  const [text, setText] = useState('')
  const all = useMemo(() => filesBelow(x.folders), [x])
  const now = useMemo(() => filesBelow(x.folders, chosen), [x, chosen])
  const parents = useMemo(() => new Set(x.folders.flatMap((f) => above(f.path).slice(0, 1))), [x])
  const rows = useMemo(() => shown(x.folders, open, text), [x, open, text])
  const turn = (path: string) => { const next = new Set(open); if (!next.delete(path)) next.add(path); setOpen(next) }
  return (
    <>
      <div className="code-tree-tools">
        <input type="search" aria-label="Find a folder" placeholder="Find a folder" value={text} onChange={(e) => setText(e.target.value)} onKeyDown={(e) => { if (e.key === 'Enter') e.preventDefault() }} />
        {chosen.size > 0 && <button type="button" onClick={() => choose(new Set())}>Clear</button>}
      </div>
      <ul className="code-tree" aria-label="Folders of the repository">
        {rows.slice(0, MOST_ROWS).map(({ path }) => {
          const total = all.get(path) ?? 0, some = now.get(path) ?? 0, name = nameOfFolder(path) || x.project
          return (
            <li key={path} style={{ paddingLeft: 6 + depthOf(path) * 18 }}>
              {parents.has(path) && !text.trim() ? <IconButton icon={open.has(path) ? 'down' : 'right'} label={`${open.has(path) ? 'Close' : 'Open'} ${name}`} aria-expanded={open.has(path)} onClick={() => turn(path)} /> : <span className="leaf" />}
              <label title={path || 'The whole repository'}>
                <input type="checkbox" checked={some === total} ref={(box) => { if (box) box.indeterminate = some > 0 && some < total }} onChange={() => choose(toggle(x.folders, chosen, path))} />
                <Icon name="folder" size={14} /> {name} <span className="muted small">{some > 0 && some < total ? `${formatCount(some)} of ${count(total, 'file')}` : count(total, 'file')}</span>
              </label>
            </li>
          )
        })}
        {rows.length > MOST_ROWS && <li className="muted small">{formatCount(rows.length - MOST_ROWS)} more. Enter a longer text to find a folder.</li>}
        {!rows.length && <li className="muted small">No folder has this in its name.</li>}
      </ul>
    </>
  )
}
