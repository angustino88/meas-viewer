import { keepPreviousData, useMutation, useQuery } from '@tanstack/react-query'
import { useVirtualizer } from '@tanstack/react-virtual'
import { type MouseEvent, type ReactNode, useEffect, useMemo, useRef, useState } from 'react'
import { api } from '../../api/client'
import { queryClient } from '../../api/queryClient'
import type { CodeLink, CodeUse, Group, ProbeResult } from '../../api/types'
import { formatSeconds } from '../../shared/format'
import { IconButton, Notice, Spinner } from '../../shared/ui'
import { SignalPicker } from '../analysis/SignalPicker'
import { signalsOf } from '../workspace/compare'
import { useProbeValues } from '../workspace/data'
import { useWorkspace } from '../workspace/store'
import { type CodeView, count, howKnown, linkOf, linksOf, type Named } from './code'
import { insideComment, isCode, tokens } from './highlight'
import { ListAndCode } from './ListAndCode'

const MOST_PATHS = 300
const ROW = 19 // px, as .code-line in styles.css
const MOST_BACK = 100
interface Mark { path: string; line: number; end: number }
/** The open recording, whose values are next to the code. `close`: to look at the graph */
export interface Recording { id: string; groups: Group[]; close: () => void }
const NONE: CodeLink[] = []

const aboutName = (id: string, x: Named) => ({ queryKey: ['code-name', id, x.name, x.path, x.line], queryFn: () => api.codeName(id, x.name, x.path, x.line), staleTime: Infinity })

/** Search, files and what a name is on the left, and the code on the right */
export function Browse({ view, edit, recording }: { view: Extract<CodeView, { show: 'code' }>; edit: boolean; recording?: Recording }) {
  const { id } = view
  const [text, setText] = useState(view.text ?? '')
  const [wanted, setWanted] = useState(view.text ?? '')
  const [seen, setSeen] = useState<{ marks: Mark[]; at: number }>(() => (view.path ? { marks: [{ path: view.path, line: view.line ?? 1, end: view.end ?? view.line ?? 0 }], at: 0 } : { marks: [], at: -1 }))
  const [named, setNamed] = useState<Named | null>(view.named ?? null)
  const links = useQuery({ ...linksOf(id, recording?.id ?? ''), enabled: !!recording }).data ?? NONE
  useEffect(() => { const timer = setTimeout(() => setWanted(text.trim()), 250); return () => clearTimeout(timer) }, [text])
  const mark = seen.marks[seen.at] ?? null
  const go = (to: Mark) => setSeen(({ marks, at }) => {
    const before = marks.slice(Math.max(at + 2 - MOST_BACK, 0), at + 1)
    return { marks: [...before, to], at: before.length }
  })
  const step = (by: number) => setSeen((x) => ({ ...x, at: x.at + by }))
  const line = (x: { path: string; line: number }) => go({ path: x.path, line: x.line, end: x.line })
  const jump = async (x: Named) => {
    setNamed(x)
    const found = await queryClient.fetchQuery(aboutName(id, x)).catch(() => null) // the list says what is wrong
    const to = found?.definitions.find((d) => d.path !== x.path || d.line !== x.line)
    if (to) line(to)
  }
  useEffect(() => { if (view.named) void jump(view.named) }, [])
  return (
    <>
      <h3>{view.name}</h3>
      <ListAndCode>
        <div className="code-find">
          <input type="search" aria-label="Search the code" placeholder="AEB_Status, Aeb_*, 0x501 or a file" value={text} onChange={(e) => { setText(e.target.value); setNamed(null) }} />
          {named ? <About id={id} named={named} mark={mark} links={links} edit={edit} recording={recording} go={line} close={() => setNamed(null)} /> : <Hits id={id} wanted={wanted} mark={mark} go={go} />}
        </div>
        {mark ? <File id={id} mark={mark} go={go} name={named?.name ?? ''} links={links} recording={recording} pick={setNamed} jump={jump}>
          <IconButton icon="back" label="Back to the place before" disabled={seen.at <= 0} onClick={() => step(-1)} />
          <IconButton icon="right" label="Forward again" disabled={seen.at >= seen.marks.length - 1} onClick={() => step(1)} />
        </File> : <p className="empty">Search for a signal, a function or a message, or choose a file.</p>}
      </ListAndCode>
    </>
  )
}

function Hits({ id, wanted, mark, go }: { id: string; wanted: string; mark: Mark | null; go: (to: Mark) => void }) {
  const paths = useQuery({ queryKey: ['code-paths', id], queryFn: () => api.codePaths(id), staleTime: Infinity })
  const found = useQuery({ queryKey: ['code-search', id, wanted], queryFn: () => api.searchCode(id, wanted), enabled: !!wanted, staleTime: Infinity, placeholderData: keepPreviousData })
  const files = (paths.data ?? []).filter((p) => p.toLowerCase().includes(wanted.toLowerCase()))
  const shown = files.slice(0, wanted ? 20 : MOST_PATHS)
  const error = paths.error ?? (wanted ? found.error : null)
  const places = wanted ? found.data?.places ?? [] : []
  const similar = wanted ? Object.values(found.data?.similar ?? {}).flat() : []
  return (
    <div className="code-hits">
      {error && <Notice tone="error">{error.message}</Notice>}
      {!paths.data && !error && <Spinner label="Loading" />}
      {similar.length > 0 && <p className="muted small">Not found. These names have the same words: {similar.join(', ')}</p>}
      {places.map((p) => (
        <button key={`${p.path}:${p.line}`} type="button" aria-pressed={mark?.path === p.path && mark.line === p.line} onClick={() => go({ path: p.path, line: p.line, end: p.line })}>
          <b>{p.function || p.path.split('/').at(-1)}</b>{p.writes && <span className="tag" title="Something that you look for gets a value here">writes</span>}
          <span className="muted small block">{p.path}:{p.line}</span>
          {p.lines.map((l) => <code key={l.line}>{l.text}</code>)}
        </button>
      ))}
      {!!found.data?.more && wanted && <p className="muted small">and {count(found.data.more, 'more place')}</p>}
      {wanted && found.data && !places.length && !shown.length && <p className="empty">Nothing found.</p>}
      {places.length > 0 && shown.length > 0 && <h4>Files</h4>}
      {shown.map((p) => <button key={p} type="button" className="code-path" aria-pressed={mark?.path === p} onClick={() => go({ path: p, line: 1, end: 0 })}>{p}</button>)}
      {files.length > shown.length && <p className="muted small">and {count(files.length - shown.length, 'more file')}</p>}
    </div>
  )
}

const KINDS: Record<CodeUse['kind'], string> = { function: 'Function', constant: 'Constant', variable: 'Variable', type: 'Type', '': '' }

/** Where a name comes from, and each line that uses it */
function About({ id, named, mark, links, edit, recording, go, close }: { id: string; named: Named; mark: Mark | null; links: CodeLink[]; edit: boolean; recording?: Recording; go: (to: CodeUse) => void; close: () => void }) {
  const { data, error } = useQuery(aboutName(id, named))
  const Row = ({ x }: { x: CodeUse }) => (
    <button type="button" aria-pressed={mark?.path === x.path && mark.line === x.line} onClick={() => go(x)}>
      <span className="small">{x.path}:{x.line}{x.function && !x.kind && <span className="muted"> in {x.function}</span>}</span>{x.writes && !x.kind && <span className="tag" title="It gets a value here, or is sent">writes</span>}
      <code>{x.text}</code>
    </button>
  )
  return (
    <div className="code-hits" role="region" aria-label={`About ${named.name}`}>
      <div className="code-about">
        <div><b>{named.name}</b>{data && <p className="muted small">{[KINDS[data.definitions[0]?.kind ?? ''], data.within && `only in ${data.within}`].filter(Boolean).join(', ')}</p>}</div>
        <IconButton icon="close" label="Back to the search" onClick={close} />
      </div>
      {recording && data && <SignalOf key={`${named.name}:${named.path}`} id={id} named={named} within={data.within} canBe={data.definitions[0]?.kind === 'variable'} links={links} edit={edit} recording={recording} />}
      {error ? <Notice tone="error">{error.message}</Notice> : !data ? <Spinner label="Searching" /> : (
        <>
          {data.definitions.length ? <><h4>Defined here</h4>{data.definitions.map((x) => <Row key={`${x.path}:${x.line}`} x={x} />)}</> : <p className="muted small">Its definition was not found. It can be from a library, or made by a macro.</p>}
          <h4>{data.more ? `The first ${count(data.uses.length, 'line')} that use it` : data.uses.length === 1 ? '1 line uses it' : `${count(data.uses.length, 'line')} use it`}</h4>
          {data.uses.map((x) => <Row key={`${x.path}:${x.line}`} x={x} />)}
        </>
      )}
    </div>
  )
}

/** What a variable was at P1, with the text of a state */
function valueOf(x: ProbeResult | undefined, unit = ''): string {
  if (x?.status !== 'ready') return '…'
  const { value, text } = x.p1
  if (value === null) return 'no value'
  return text !== null ? `${text}${typeof value === 'number' ? ` (${value})` : ''}` : `${typeof value === 'number' ? Number(value.toPrecision(6)) : value}${unit && ` ${unit}`}`
}

/** Which signal of the recording a variable is, and how that is known */
function SignalOf({ id, named, within, canBe, links, edit, recording }: { id: string; named: Named; within: string; canBe: boolean; links: CodeLink[]; edit: boolean; recording: Recording }) {
  const [choosing, setChoosing] = useState(false)
  const link = linkOf(links, named.name, named.path, within)
  const groups = signalsOf(recording.groups)
  const signal = link?.signal ? groups.get(link.signal) : undefined
  const { values } = useProbeValues(recording.id, signal ? [signal.signal.id] : [])
  const done = () => { setChoosing(false); void queryClient.invalidateQueries({ queryKey: ['code-links'] }) }
  // A variable of one function or file is only known there, so another one with the same name is not meant.
  const say = useMutation({ mutationFn: (x: { signal_name: string; group: string }) => api.linkCode(id, { name: named.name, path: within ? named.path : '', ...x }), onSuccess: done })
  const forget = useMutation({ mutationFn: (link: string) => api.unlinkCode(id, link), onSuccess: done })
  const error = say.error ?? forget.error
  if (!link && !(canBe && edit)) return null
  return (
    <div className="code-signal">
      {link && <>
        <p>Signal <b>{link.signal_name}</b>{signal ? <>: <b>{valueOf(values.get(signal.signal.id), signal.signal.unit)}</b> at P1</> : ', not in this recording'}</p>
        <p className="muted small">{howKnown(link)}</p>
      </>}
      {choosing ? <SignalPicker groups={recording.groups} value={null} onPick={(s) => say.mutate({ signal_name: s.name, group: groups.get(s.id)?.group.name ?? '' })} /> : (
        <p className="code-actions">
          {signal && <button type="button" className="link small" onClick={() => { useWorkspace.getState().addMany([signal]); recording.close() }}>Show in the graph</button>}
          {edit && <button type="button" className="link small" onClick={() => setChoosing(true)}>{link ? 'Choose another signal' : 'Choose its signal'}</button>}
          {edit && link?.id && <button type="button" className="link small" disabled={forget.isPending} onClick={() => forget.mutate(link.id!)}>Delete this link</button>}
        </p>
      )}
      {error && <Notice tone="error">{error.message}</Notice>}
    </div>
  )
}

function File({ id, mark, go, name, links, recording, pick, jump, children }: { id: string; mark: Mark; go: (to: Mark) => void; name: string; links: CodeLink[]; recording?: Recording; pick: (x: Named) => void; jump: (x: Named) => void; children: ReactNode }) {
  const { data, error } = useQuery({ queryKey: ['code-file', id, mark.path], queryFn: () => api.codeFile(id, mark.path), staleTime: Infinity })
  const box = useRef<HTMLDivElement>(null)
  const lines = useMemo(() => data?.text.split('\n') ?? [], [data])
  const longest = useMemo(() => lines.reduce((most, x) => Math.max(most, x.length + 3 * x.split('\t').length), 0), [lines])
  const comments = useMemo(() => (data && isCode(data.path) ? insideComment(data.text) : null), [data])
  const virtual = useVirtualizer({ count: lines.length, getScrollElement: () => box.current, estimateSize: () => ROW, overscan: 20 })
  useEffect(() => { if (lines.length) virtual.scrollToIndex(Math.min(mark.line, lines.length) - 1, { align: mark.end > mark.line ? 'start' : 'center' }) }, [mark, lines, virtual])
  const around = (line: number) => data?.functions.find((f) => f.line <= line && line <= f.end)?.name ?? ''
  const rows = virtual.getVirtualItems().map(({ index, start }) => {
    const parts = comments && tokens(lines[index]!, comments.has(index))
    const names = links.length && parts ? [...new Set(parts.flatMap((t) => (t.kind === 'name' ? [t.text] : [])))] : []
    return { index, start, parts, known: names.flatMap((n) => { const x = linkOf(links, n, mark.path, around(index + 1)); return x?.signal ? [x] : [] }) }
  })
  const p1 = useWorkspace((s) => (s.probeCount > 0 ? s.probes?.p1 : undefined))
  const { values } = useProbeValues(recording?.id ?? '', p1 === undefined ? [] : [...new Set(rows.flatMap((r) => r.known.map((x) => x.signal!)))].sort())
  const units = useMemo(() => signalsOf(recording?.groups ?? []), [recording?.groups])
  const inside = [...(data?.functions ?? [])].reverse().find((f) => f.line <= mark.line && mark.line <= f.end)
  const click = (e: MouseEvent) => {
    const at = (e.target as HTMLElement).closest<HTMLElement>('[data-name]')
    if (!at || !data || !getSelection()?.isCollapsed) return // somebody marks text to copy it
    const x = { name: at.dataset.name!, path: data.path, line: Number(at.closest<HTMLElement>('[data-line]')!.dataset.line) }
    if (e.ctrlKey || e.metaKey) jump(x)
    else pick(x)
  }
  return (
    <div className="code-file">
      <div className="code-bar">
        {children}
        <p className="code-name">{mark.path}</p>
        {links.some((x) => x.signal) && <span className="muted small">{p1 === undefined ? 'Switch on P1 to see values' : `Values at P1, ${formatSeconds(p1, 3)} s`}</span>}
        {!!data?.functions.length && <select aria-label="Go to a function" value={inside?.line ?? ''} onChange={(e) => { const f = data.functions.find((x) => x.line === Number(e.target.value)); if (f) go({ path: mark.path, line: f.line, end: f.line }) }}>
          <option value="" disabled>{count(data.functions.length, 'function')}</option>
          {data.functions.map((f) => <option key={f.line} value={f.line}>{f.name}</option>)}
        </select>}
      </div>
      {error ? <Notice tone="error">{error.message}</Notice> : !data && <Spinner label="Loading" />}
      <div ref={box} className="code-text" tabIndex={0} role="region" aria-label={`Code of ${mark.path}`} title={comments ? 'Click a name to see where it is used. Ctrl and click goes to its definition.' : undefined} onClick={click}>
        <div style={{ height: virtual.getTotalSize(), minWidth: `calc(${longest}ch + 80px)` }}>
          {rows.map(({ index, start, parts, known }) => (
            <div key={index} data-line={index + 1} className={`code-line ${index + 1 >= mark.line && index + 1 <= mark.end ? 'marked' : ''}`} style={{ transform: `translateY(${start}px)` }}>
              <span>{index + 1}</span>
              {parts ? parts.map((t, i) => (t.kind === 'name' || t.kind === 'call'
                ? <span key={i} data-name={t.text} className={`${t.kind === 'call' ? 'call' : ''} ${t.text === name ? 'same' : ''}`}>{t.text}</span>
                : t.kind ? <span key={i} className={t.kind}>{t.text}</span> : t.text)) : lines[index]}
              {p1 !== undefined && known.length > 0 && <span className="code-value">{known.map((x) => `${x.name}: ${valueOf(values.get(x.signal!), units.get(x.signal!)?.signal.unit)}`).join(', ')}</span>}
            </div>
          ))}
        </div>
      </div>
    </div>
  )
}
