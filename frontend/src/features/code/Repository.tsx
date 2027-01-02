import { useMutation } from '@tanstack/react-query'
import { type FormEvent, useEffect, useId, useMemo, useRef, useState } from 'react'
import { api } from '../../api/client'
import type { CodeModule, CodeRepository } from '../../api/types'
import { formatCount } from '../../shared/format'
import { HistoryField } from '../../shared/HistoryField'
import { Icon, Notice, Spinner } from '../../shared/ui'
import { openTokens, useTokens } from '../account/MyTokens'
import { savedFor } from '../account/tokens'
import { chooseCode, count, importRepository, useImporting } from './code'
import { FileTree } from './FileTree'
import { filesIn, nameOfPath, type Paths, serviceOf, services, topOf, treeOf, useHosts } from './folders'
import { addressesIn, forgetAddress, namesIn, remember, setUsed, useUsed } from './history'
import { fitting, isImported, patternsIn, typesOf } from './patterns'
import { FileBadge, kindColor } from './TreeIcon'

const MOST_FILES = 50_000 // of a version, as on the server
const MOST_TYPES = 10

/** Imports some files of a repository on GitHub or Bitbucket: first its address, then its folders */
export function Repository({ space, done }: { space: string; done: () => void }) {
  const hosts = useHosts(true).data?.hosts ?? []
  const [from, setFrom] = useState({ address: '', ref: '', token: '' })
  const [found, setFound] = useState<CodeRepository | null>(null)
  const control = useRef(new AbortController())
  useEffect(() => () => control.current.abort(), [])
  const read = useMutation({
    mutationFn: () => { control.current = new AbortController(); return api.codeFolders(space, from, control.current.signal) },
    onSuccess: (x) => {
      setFound(x)
      const address = /^\s*(git clone\s+)?ssh:/i.test(from.address) ? x.address : from.address // the port of ssh:// is not that of the web pages
      setUsed(remember(useUsed.getState().all, { ...from, address, name: x.ref }))
    },
  })
  const saved = savedFor(useTokens()?.servers ?? [], from.address)
  const used = useUsed((s) => s.all)
  const addresses = useMemo(() => addressesIn(used).map((x) => ({ value: x.address, more: x.name })), [used])
  const names = useMemo(() => namesIn(used, from.address).map((value) => ({ value })), [used, from.address])
  if (found) return <Choose space={space} x={found} token={from.token} update={setFound} change={() => setFound(null)} done={done} />
  const set = (some: Partial<typeof from>) => setFrom({ ...from, ...some })
  const submit = (e: FormEvent) => { e.preventDefault(); if (!read.isPending) read.mutate() }
  return (
    <form className="code-add" onSubmit={submit}>
      <HistoryField label="Address of the repository" required autoFocus maxLength={2000} value={from.address} placeholder={`https://${hosts[0] ?? 'github.com'}/owner/name`} set={(address) => set({ address })}
        before={addresses} pick={(address) => set({ address, ref: used.find((x) => x.address === address)?.ref ?? '' })} forget={(address) => setUsed(forgetAddress(used, address))}>
        <p className="muted small">It can also be the link of a folder or a branch, as the browser shows it.</p>
      </HistoryField>
      <HistoryField label="Branch, tag or commit" maxLength={300} value={from.ref} placeholder="The usual branch" set={(ref) => set({ ref })} before={names} />
      <label>Token, for a private repository<input type="password" autoComplete="off" maxLength={4000} value={from.token} placeholder={saved ? `Empty: your saved token${saved.own!.ending && ` …${saved.own!.ending}`}` : ''} onChange={(e) => set({ token: e.target.value })} /></label>
      <p className="muted small">{saved ? 'You do not have to enter one, because Meadas uses your saved token.' : 'It only requires permission to read the contents of the repository. Meadas uses it for this import and does not store it.'} <button type="button" className="link small" onClick={() => openTokens()}>{saved ? 'My tokens' : 'Enter it only once'}</button></p>
      {read.error && <Notice tone="error">{read.error.message}</Notice>}
      {read.isPending && <Spinner label={`Reading the folders from ${from.address ? serviceOf(from.address) : services(hosts)}`} />}
      <footer><button type="submit" className="primary" disabled={read.isPending || !from.address.trim()}>Show the folders</button></footer>
    </form>
  )
}

/** `draft`: what is typed and not in the list yet. It counts already, so that the tree shows what it does. */
interface Patterns { list: string[]; draft: string }
const NONE: Patterns = { list: [], draft: '' }
const allOf = (x: Patterns) => [...new Set([...x.list, ...patternsIn(x.draft)])]

function Choose({ space, x, token, update, change, done }: { space: string; x: CodeRepository; token: string; update: (to: CodeRepository) => void; change: () => void; done: () => void }) {
  const root = useMemo(() => treeOf(x.folders, x.modules), [x])
  const everything = useMemo(() => filesIn(root), [root])
  // The folder of the link, with all that is in it
  const [ticked, setTicked] = useState<Paths>(() => new Set(x.folder ? everything.filter((f) => f.startsWith(`${x.folder}/`)) : []))
  const [include, setInclude] = useState(NONE)
  const [exclude, setExclude] = useState(NONE)
  const rules = useMemo(() => ({ include: allOf(include), exclude: allOf(exclude) }), [include, exclude])
  const files = useMemo(() => [...ticked].filter((f) => isImported(rules, f)), [ticked, rules])
  const types = useMemo(() => typesOf(ticked.size ? ticked : everything), [ticked, everything])
  const top = useMemo(() => topOf(root, ticked), [root, ticked])
  const [project, setProject] = useState<string | null>(null) // null: as suggested
  const [version, setVersion] = useState(x.version)
  const [entered, setEntered] = useState<Record<string, string>>({}) // tokens for submodules, by their addresses
  const tokens = Object.entries(entered).filter(([, t]) => t.trim()).map(([address, t]) => ({ address, token: t }))
  const control = useRef(new AbortController())
  useEffect(() => () => control.current.abort(), [])
  const again = useMutation({
    // The same commit, also when somebody has changed the branch meanwhile
    mutationFn: () => { control.current = new AbortController(); return api.codeFolders(space, { address: x.address, ref: x.commit, token, tokens }, control.current.signal) },
    onSuccess: ({ folders, skipped, modules }) => update({ ...x, folders, skipped, modules }),
  })
  const running = useImporting((s) => s.now?.running)
  const name = project ?? (nameOfPath(top) || x.project).slice(0, 100)
  const ready = !running && files.length > 0 && files.length <= MOST_FILES && !!name.trim() && !!version.trim()
  const setExcluded = (pattern: string, on: boolean) => setExclude((e) => {
    const list = allOf(e).filter((p) => p !== pattern)
    return { list: on ? [...list, pattern] : list, draft: '' }
  })
  const submit = (e: FormEvent) => {
    e.preventDefault()
    if (!ready) return
    void importRepository(space, { address: x.address, commit: x.commit, files, top, token, tokens }, { project: name.trim(), version: version.trim() }).then((v) => { if (v) chooseCode(space, v) })
    done()
  }
  const left = ticked.size - files.length
  const skipped = Object.entries(x.skipped)
  const missing = x.modules.filter((m) => m.why)
  return (
    <form className="code-repository" onSubmit={submit}>
      <p className="code-from"><b>{x.address.replace(/^https:\/\//, '')}</b> <span className="tag">{x.ref === x.commit ? 'commit' : x.ref}</span> <span className="muted" title={x.commit}>{x.commit.slice(0, 8)}</span> <button type="button" className="link small" onClick={change}>Change</button></p>
      <div className="code-choose">
        <FileTree root={root} name={x.project} start={x.folder} ticked={ticked} tick={setTicked} rules={rules} exclude={setExcluded} />
        <div className="code-options">
          <PatternList label="Include only" placeholder="All files, or for example *.c, *.h" x={include} set={setInclude} files={ticked} />
          <PatternList label="Exclude" placeholder="For example test, *.xml, docs/old" x={exclude} set={setExclude} files={ticked} />
          {types.length > 1 && <div className="code-types" role="group" aria-label="File types">
            <span>File types</span>
            {types.slice(0, MOST_TYPES).map(({ pattern, files: n }) => {
              const on = !rules.exclude.includes(pattern)
              return <button key={pattern} type="button" style={kindColor(pattern)} aria-pressed={on} title={on ? `Exclude all ${pattern}` : `Include ${pattern} again`} onClick={() => setExcluded(pattern, on)}><FileBadge name={pattern} /><span className="type">{pattern.slice(1)}</span><span className="small">{formatCount(n)}</span></button>
            })}
          </div>}
          <label>Project<input required maxLength={100} value={name} onChange={(e) => setProject(e.target.value)} /></label>
          <label>Version<input required maxLength={100} value={version} title="Use the version that was installed in the vehicle during the recording. Otherwise, the code does not match the recording" onChange={(e) => setVersion(e.target.value)} /></label>
          {running && <Notice tone="warning">Another version is being imported. Wait until it is finished.</Notice>}
          {files.length > MOST_FILES && <Notice tone="error">A version can have {formatCount(MOST_FILES)} files. Choose fewer.</Notice>}
          <footer>
            <p role="status">{!ticked.size ? 'Tick the folders of your control unit, also those with shared headers.' : <><b>{count(files.length, 'file')}</b> to import{left > 0 && <span className="muted">, {formatCount(left)} left out by the rules</span>}</>}</p>
            <button type="submit" className="primary" disabled={!ready}>Import</button>
          </footer>
        </div>
      </div>
      {skipped.length > 0 && <p className="muted small">Not listed: {skipped.map(([why, n]) => `${count(n, 'file')} (${why})`).join(', ')}.</p>}
      {missing.length > 0 && <Missing modules={missing} entered={entered} set={(address, to) => setEntered({ ...entered, [address]: to })} read={() => again.mutate()} reading={again.isPending} ready={tokens.length > 0} error={again.error?.message} />}
    </form>
  )
}

/** Submodules that could not be read. One that another token can perhaps read has a field for it, once for each repository. */
function Missing({ modules, entered, set, read, reading, ready, error }: { modules: CodeModule[]; entered: Record<string, string>; set: (address: string, to: string) => void; read: () => void; reading: boolean; ready: boolean; error?: string }) {
  const needs = modules.filter((m) => m.needs_token)
  return (
    <Notice tone="warning">
      {count(modules.length, 'submodule')} could not be read, so the tree does not have {modules.length === 1 ? 'its' : 'their'} files:
      <ul className="code-missing">{modules.map((m) => {
        const name = m.address.replace(/^https:\/\//, '')
        return (
          <li key={m.path}><b>{m.path}</b> @ {m.commit.slice(0, 8)}{name && ` (${name})`}: {m.why}
            {needs.find((o) => o.address === m.address) === m && <input type="password" autoComplete="off" maxLength={4000} aria-label={`Token for ${name}`} placeholder={`Token for ${name}`} value={entered[m.address] ?? ''} onChange={(e) => set(m.address, e.target.value)}
              onKeyDown={(e) => { if (e.key === 'Enter') { e.preventDefault(); if (ready && !reading) read() } }} />}
          </li>
        )
      })}</ul>
      {needs.length > 0 && <div className="code-again">
        <button type="button" disabled={!ready || reading} onClick={read}>Read again</button>
        {reading ? <Spinner label="Reading the submodules" /> : <span className="small">Enter a token that can read the repository. Meadas also tries it for the other submodules on the same server, and does not keep it.</span>}
      </div>}
      {error && <p role="alert">{error}</p>}
    </Notice>
  )
}

/** Patterns such as *.xml. Each one says how many of the ticked files it fits to, because a typing error fits to none. */
function PatternList({ label, placeholder, x, set, files }: { label: string; placeholder: string; x: Patterns; set: (to: Patterns) => void; files: Paths }) {
  const id = useId()
  const hits = useMemo(() => new Map(x.list.map((p) => { let n = 0; for (const f of files) if (fitting([p], f)) n++; return [p, n] })), [x.list, files])
  const keep = () => set({ list: allOf(x), draft: '' })
  return (
    <div className="code-rules">
      <label htmlFor={id}>{label}</label>
      <div className="code-patterns">
        {x.list.map((p) => (
          <span key={p} className="tag" title={`${p}: ${count(hits.get(p)!, 'ticked file')}`}><span>{p}</span> <span className="muted">{formatCount(hits.get(p)!)}</span>
            <button type="button" aria-label={`Remove ${p}`} title={`Remove ${p}`} onClick={() => set({ ...x, list: x.list.filter((o) => o !== p) })}><Icon name="close" size={12} /></button>
          </span>
        ))}
        <input id={id} autoComplete="off" spellCheck={false} maxLength={2000} value={x.draft} placeholder={x.list.length ? 'Add another' : placeholder} title="Names with * for any letters, with commas between them. A name without / fits anywhere in the repository"
          onChange={(e) => { const draft = e.target.value; if (draft.endsWith(',')) set({ list: allOf({ ...x, draft }), draft: '' }); else set({ ...x, draft }) }}
          onKeyDown={(e) => { if (e.key === 'Enter') { e.preventDefault(); keep() } else if (e.key === 'Backspace' && !x.draft && x.list.length) set({ list: x.list.slice(0, -1), draft: '' }) }} />
      </div>
    </div>
  )
}
