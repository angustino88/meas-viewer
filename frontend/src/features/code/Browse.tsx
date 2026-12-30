import { keepPreviousData, useMutation, useQuery } from '@tanstack/react-query'
import { useVirtualizer } from '@tanstack/react-virtual'
import { type KeyboardEvent, type MouseEvent, type ReactNode, useEffect, useMemo, useRef, useState } from 'react'
import { api } from '../../api/client'
import { queryClient } from '../../api/queryClient'
import type { CodeFound, CodeLink, CodeUse, Group, ProbeResult } from '../../api/types'
import { formatSeconds } from '../../shared/format'
import { IconButton, Notice, Spinner } from '../../shared/ui'
import { SignalPicker } from '../analysis/SignalPicker'
import { signalsOf } from '../workspace/compare'
import { useProbeValues } from '../workspace/data'
import { useWorkspace } from '../workspace/store'
import { type CodeView, count, howKnown, type Kept, linkOf, linksOf, type Mark, type Named } from './code'
import { FindBar, useFind } from './FindBar'
import { insideComment, isCode, isConstant, tokens } from './highlight'
import { ListAndCode } from './ListAndCode'
import { PathTree } from './PathTree'
import { type Cursor, cut, escaped, moveCursor, rangesIn, wordsOf, wordsPattern } from './reading'
import { useCopy } from './useCopy'

const MOST_FILES = 20 // below what was found
const ROW = 19 // px, as .code-line in styles.css
const MOST_BACK = 100
/** The open recording, whose values are next to the code. `close`: to look at the graph */
export interface Recording { id: string; groups: Group[]; close: () => void }
const NONE: CodeLink[] = []

const aboutName = (id: string, x: Named) => ({ queryKey: ['code-name', id, x.name, x.path, x.line], queryFn: () => api.codeName(id, x.name, x.path, x.line), staleTime: Infinity })

/** Search, files and what a name is on the left, and the code on the right. `place`: where somebody was before, and where this is kept */
export function Browse({ view, edit, recording, place }: { view: Extract<CodeView, { show: 'code' }>; edit: boolean; recording?: Recording; place: Kept }) {
  const { id } = view
  const [old] = useState(place.reading)
  const [text, setText] = useState(old?.text ?? view.text ?? '')
  const [wanted, setWanted] = useState(text.trim())
  const [seen, setSeen] = useState<{ marks: Mark[]; at: number }>(() => (old ? { marks: old.marks.map((m, i) => (i === old.at ? { ...m, top: place.top } : m)), at: old.at }
    : view.path ? { marks: [{ path: view.path, line: view.line ?? 1, end: view.end ?? view.line ?? 0 }], at: 0 } : { marks: [], at: -1 }))
  const [named, setNamed] = useState<Named | null>(old ? old.named : view.named ?? null)
  useEffect(() => { place.reading = { text, named, ...seen } }, [place, text, named, seen])
  const links = useQuery({ ...linksOf(id, recording?.id ?? ''), enabled: !!recording }).data ?? NONE
  const found = useQuery({ queryKey: ['code-search', id, wanted], queryFn: () => api.searchCode(id, wanted), enabled: !!wanted, staleTime: Infinity, placeholderData: keepPreviousData })
  const similar = found.data?.similar
  const words = useMemo(() => (named ? new RegExp(`(?<!\\w)${escaped(named.name)}(?!\\w)`, 'g') : wordsPattern([...wordsOf(wanted), ...(wanted ? Object.values(similar ?? {}).flat() : [])])), [named, wanted, similar])
  useEffect(() => { const timer = setTimeout(() => setWanted(text.trim()), 250); return () => clearTimeout(timer) }, [text])
  const mark = seen.marks[seen.at] ?? null
  /** The way back leads to the lines that were in view. */
  const leave = (marks: Mark[], at: number) => { const { top } = place; delete place.top; return marks.map((m, i) => (i === at ? { ...m, top } : m)) }
  const go = (to: Mark) => { const all = leave(seen.marks, seen.at), before = all.slice(Math.max(seen.at + 2 - MOST_BACK, 0), seen.at + 1); setSeen({ marks: [...before, to], at: before.length }) }
  const step = (by: number) => setSeen({ marks: leave(seen.marks, seen.at), at: seen.at + by })
  const latest = useRef(go) // a definition can be found after somebody has gone on
  useEffect(() => { latest.current = go })
  const line = (x: { path: string; line: number }) => latest.current({ path: x.path, line: x.line, end: x.line })
  const jump = async (x: Named) => {
    setNamed(x)
    const found = await queryClient.fetchQuery(aboutName(id, x)).catch(() => null) // the list says what is wrong
    const to = found?.definitions.find((d) => d.path !== x.path || d.line !== x.line)
    if (to) line(to)
  }
  useEffect(() => { if (view.named && !old) void jump(view.named) }, [])
  return (
    <>
      <h3>{view.name}</h3>
      <ListAndCode>
        <div className="code-find">
          <input type="search" aria-label="Search the code" placeholder="AEB_Status, Aeb_*, 0x501 or a file" value={text} onChange={(e) => { setText(e.target.value); setNamed(null) }} />
          {named ? <About id={id} named={named} mark={mark} words={words} links={links} edit={edit} recording={recording} go={line} close={() => setNamed(null)} />
            : <Hits id={id} wanted={wanted} found={found} words={words} mark={mark} go={go} place={place} />}
        </div>
        {mark ? <File id={id} mark={mark} go={go} name={named?.name ?? ''} words={named ? null : words} links={links} recording={recording} pick={setNamed} jump={jump} scrolled={(top) => { place.top = top }}>
          <IconButton icon="back" label="Back to the place before" disabled={seen.at <= 0} onClick={() => step(-1)} />
          <IconButton icon="right" label="Forward again" disabled={seen.at >= seen.marks.length - 1} onClick={() => step(1)} />
        </File> : <p className="empty">Search for a signal, a function or a message, or choose a file.</p>}
      </ListAndCode>
    </>
  )
}

/** A line in a list, with what was searched for */
const Line = ({ text, words }: { text: string; words: RegExp | null }) => <code>{cut([{ text, kind: '' }], rangesIn(text, words)).map((p, i) => (p.hit ? <mark key={i}>{p.text}</mark> : p.text))}</code>

function Hits({ id, wanted, found, words, mark, go, place }: { id: string; wanted: string; found: { data?: CodeFound; error: Error | null }; words: RegExp | null; mark: Mark | null; go: (to: Mark) => void; place: Kept }) {
  const paths = useQuery({ queryKey: ['code-paths', id], queryFn: () => api.codePaths(id), staleTime: Infinity })
  const error = paths.error ?? (wanted ? found.error : null)
  const open = (path: string) => go({ path, line: 1, end: 0 })
  if (!wanted && paths.data) return <PathTree paths={paths.data} shown={mark?.path ?? ''} kept={place.folders} keep={(folders) => { place.folders = folders }} go={open} />
  const files = (paths.data ?? []).filter((p) => p.toLowerCase().includes(wanted.toLowerCase()))
  const shown = files.slice(0, MOST_FILES)
  const places = found.data?.places ?? []
  const similar = Object.values(found.data?.similar ?? {}).flat()
  return (
    <div className="code-hits">
      {error && <Notice tone="error">{error.message}</Notice>}
      {!paths.data && !error && <Spinner label="Loading" />}
      {similar.length > 0 && <p className="muted small">Not found. These names have the same words: {similar.join(', ')}</p>}
      {places.map((p) => (
        <button key={`${p.path}:${p.line}`} type="button" aria-pressed={mark?.path === p.path && mark.line === p.line} onClick={() => go({ path: p.path, line: p.line, end: p.line })}>
          <b>{p.function || p.path.split('/').at(-1)}</b>{p.writes && <span className="tag" title="Something that you look for gets a value here">writes</span>}
          <span className="muted small block">{p.path}:{p.line}</span>
          {p.lines.map((l) => <Line key={l.line} text={l.text} words={words} />)}
        </button>
      ))}
      {!!found.data?.more && <p className="muted small">and {count(found.data.more, 'more place')}</p>}
      {found.data && !places.length && !shown.length && <p className="empty">Nothing found.</p>}
      {places.length > 0 && shown.length > 0 && <h4>Files</h4>}
      {shown.map((p) => <button key={p} type="button" className="code-path" aria-pressed={mark?.path === p} onClick={() => open(p)}>{p}</button>)}
      {files.length > shown.length && <p className="muted small">and {count(files.length - shown.length, 'more file')}. Enter more of the name, or of its folder.</p>}
    </div>
  )
}

const KINDS: Record<CodeUse['kind'], string> = { function: 'Function', constant: 'Constant', variable: 'Variable', type: 'Type', '': '' }

/** Where a name comes from, and each line that uses it */
function About({ id, named, mark, words, links, edit, recording, go, close }: { id: string; named: Named; mark: Mark | null; words: RegExp | null; links: CodeLink[]; edit: boolean; recording?: Recording; go: (to: CodeUse) => void; close: () => void }) {
  const { data, error } = useQuery(aboutName(id, named))
  const Row = ({ x }: { x: CodeUse }) => (
    <button type="button" aria-pressed={mark?.path === x.path && mark.line === x.line} onClick={() => go(x)}>
      <span className="small">{x.path}:{x.line}{x.function && !x.kind && <span className="muted"> in {x.function}</span>}</span>{x.writes && !x.kind && <span className="tag" title="It gets a value here, or is sent">writes</span>}
      <Line text={x.text} words={words} />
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

function File({ id, mark, go, name, words, links, recording, pick, jump, scrolled, children }: { id: string; mark: Mark; go: (to: Mark) => void; name: string; words: RegExp | null; links: CodeLink[]; recording?: Recording; pick: (x: Named) => void; jump: (x: Named) => void; scrolled: (top: number) => void; children: ReactNode }) {
  const { data, error } = useQuery({ queryKey: ['code-file', id, mark.path], queryFn: () => api.codeFile(id, mark.path), staleTime: Infinity })
  const box = useRef<HTMLDivElement>(null)
  const lines = useMemo(() => data?.text.split('\n') ?? [], [data])
  const longest = useMemo(() => lines.reduce((most, x) => Math.max(most, x.length + 3 * x.split('\t').length), 0), [lines])
  const comments = useMemo(() => (data && isCode(data.path) ? insideComment(data.text) : null), [data])
  const { rangeExtractor, selectAll } = useCopy(box, lines)
  const virtual = useVirtualizer({ count: lines.length, getScrollElement: () => box.current, estimateSize: () => ROW, overscan: 20, rangeExtractor })
  useEffect(() => {
    if (!lines.length) return
    if (mark.top !== undefined) virtual.scrollToOffset(mark.top)
    else virtual.scrollToIndex(Math.min(mark.line, lines.length) - 1, { align: mark.end > mark.line ? 'start' : 'center' })
  }, [mark, lines, virtual])
  /** Brings a place into view, also to the side */
  const show = (line: number, what: string, align: 'auto' | 'center') => {
    virtual.scrollToIndex(line - 1, { align })
    requestAnimationFrame(() => requestAnimationFrame(() => box.current?.querySelector(what)?.scrollIntoView({ block: 'nearest', inline: 'nearest' })))
  }
  const topLine = () => Math.floor((box.current?.scrollTop ?? 0) / ROW) + 1
  const inView = (line: number) => line >= topLine() && line * ROW <= box.current!.scrollTop + box.current!.clientHeight
  const find = useFind({ box, lines, from: () => (inView(mark.line) ? mark.line : topLine()), show: (line) => show(line, 'mark.now', inView(line) ? 'auto' : 'center'), goTo: (line) => { go({ path: mark.path, line, end: line }); box.current?.focus() } })
  const around = (line: number) => data?.functions.find((f) => f.line <= line && line <= f.end)?.name ?? ''
  const partsOf = (line: number) => (comments ? tokens(lines[line - 1]!, comments.has(line - 1)) : [{ text: lines[line - 1]!, kind: '' as const }])
  const namesOf = (line: number) => partsOf(line).flatMap((t) => (t.kind === 'name' || t.kind === 'call' ? [t.text] : []))
  const rows = virtual.getVirtualItems().map(({ index, start }) => {
    const parts = partsOf(index + 1)
    const names = links.length ? [...new Set(parts.flatMap((t) => (t.kind === 'name' ? [t.text] : [])))] : []
    return { line: index + 1, start, pieces: cut(parts, find.ranges(index + 1) ?? rangesIn(lines[index]!, words)), known: names.flatMap((n) => { const x = linkOf(links, n, mark.path, around(index + 1)); return x?.signal ? [x] : [] }) }
  })
  const p1 = useWorkspace((s) => (s.probeCount > 0 ? s.probes?.p1 : undefined))
  const { values } = useProbeValues(recording?.id ?? '', p1 === undefined ? [] : [...new Set(rows.flatMap((r) => r.known.map((x) => x.signal!)))].sort())
  const units = useMemo(() => signalsOf(recording?.groups ?? []), [recording?.groups])
  const inside = [...(data?.functions ?? [])].reverse().find((f) => f.line <= mark.line && mark.line <= f.end)
  const use = (x: Named, definition: boolean) => { if (definition) jump(x); else pick(x) }
  const click = (e: MouseEvent) => {
    const at = (e.target as HTMLElement).closest<HTMLElement>('[data-name]')
    if (!at || !data || !getSelection()?.isCollapsed) return // somebody marks text to copy it
    use({ name: at.dataset.name!, path: data.path, line: Number(at.closest<HTMLElement>('[data-row]')!.dataset.row) }, e.ctrlKey || e.metaKey)
  }
  // Without a mouse, the arrow keys go from name to name.
  const [cursor, setCursor] = useState<Cursor | null>(null)
  useEffect(() => setCursor(null), [mark, lines])
  const press = (e: KeyboardEvent) => {
    selectAll(e)
    if (e.defaultPrevented || !comments || !lines.length || e.altKey || e.shiftKey) return
    if (e.key === 'Enter' && cursor) { e.preventDefault(); return use({ name: namesOf(cursor.line)[cursor.name]!, path: mark.path, line: cursor.line }, e.ctrlKey || e.metaKey) }
    const by = { ArrowLeft: { by: -1 }, ArrowRight: { by: 1 }, ArrowUp: { down: -1 }, ArrowDown: { down: 1 } }[e.key]
    if (!by || e.ctrlKey || e.metaKey) { if (/^(Page|Home|End)/.test(e.key)) setCursor(null); return }
    e.preventDefault()
    const from = inView(mark.line) ? mark.line : topLine()
    const next = cursor ? moveCursor(namesOf, lines.length, cursor, by) : namesOf(from).length ? { line: from, name: 0 } : moveCursor(namesOf, lines.length, { line: from, name: 0 }, { down: 1 })
    if (!namesOf(next.line).length) return
    setCursor(next)
    show(next.line, '.at', 'auto')
  }
  return (
    <div className="code-file" ref={find.place}>
      <div className="code-bar">
        {children}
        <p className="code-name">{mark.path}</p>
        {links.some((x) => x.signal) && <span className="muted small">{p1 === undefined ? 'Switch on P1 to see values' : `Values at P1, ${formatSeconds(p1, 3)} s`}</span>}
        {!!data?.functions.length && <select aria-label="Go to a function" value={inside?.line ?? ''} onChange={(e) => { const f = data.functions.find((x) => x.line === Number(e.target.value)); if (f) go({ path: mark.path, line: f.line, end: f.line }) }}>
          <option value="" disabled>{count(data.functions.length, 'function')}</option>
          {data.functions.map((f) => <option key={f.line} value={f.line}>{f.name}</option>)}
        </select>}
        <IconButton icon="search" className={find.open ? 'on' : ''} label="Find in this file, or go to a line (Ctrl+F)" aria-pressed={find.open} onClick={find.toggle} />
      </div>
      {find.open && <FindBar {...find.bar} />}
      {error ? <Notice tone="error">{error.message}</Notice> : !data && <Spinner label="Loading" />}
      <div ref={box} className="code-text" tabIndex={0} role="region" aria-label={`Code of ${mark.path}`} aria-description={comments ? 'The arrow keys go from name to name. Enter shows where it is used, and Ctrl and Enter goes to its definition.' : undefined}
        onClick={click} onMouseDown={() => setCursor(null)} onKeyDown={press} onScroll={(e) => { if (lines.length) scrolled(e.currentTarget.scrollTop) }}>
        <div style={{ height: virtual.getTotalSize(), minWidth: `calc(${longest}ch + 80px)` }}>
          {rows.map(({ line, start, pieces, known }) => (
            <div key={line} data-row={line} className={`code-line ${line >= mark.line && line <= mark.end ? 'marked' : ''}`} style={{ transform: `translateY(${start}px)` }}>
              <span data-aside>{line}</span>
              {pieces.map((p, i) => {
                const text = p.hit ? <mark className={p.hit}>{p.text}</mark> : p.text
                return p.name ? <span key={i} data-name={p.name} title="Click to see where it is used. Ctrl and click goes to its definition." className={`${p.kind === 'call' ? 'call' : isConstant(p.name) ? 'constant' : ''} ${p.name === name ? 'same' : ''} ${cursor?.line === line && cursor.name === p.nth ? 'at' : ''}`}>{text}</span>
                  : <span key={i} className={p.kind}>{text}</span>
              })}
              {p1 !== undefined && known.length > 0 && <span className="code-value">{known.map((x) => `${x.name}: ${valueOf(values.get(x.signal!), units.get(x.signal!)?.signal.unit)}`).join(', ')}</span>}
            </div>
          ))}
        </div>
      </div>
      <p className="sr-only" role="status">{cursor && `Line ${cursor.line}: ${namesOf(cursor.line)[cursor.name] ?? ''}`}</p>
    </div>
  )
}
