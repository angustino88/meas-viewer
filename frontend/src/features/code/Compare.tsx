import { useVirtualizer } from '@tanstack/react-virtual'
import { useQuery } from '@tanstack/react-query'
import { Fragment, useEffect, useMemo, useRef, useState } from 'react'
import { api } from '../../api/client'
import type { CodeChange, CodeDifferenceLine, CodeVersion } from '../../api/types'
import { Notice, Spinner } from '../../shared/ui'
import type { Recording } from './Browse'
import { changeSays, type CodeView, count, isAbout, linksOf, nameOf, signalsIn, versionsBefore } from './code'
import { insideComment, isCode, tokens } from './highlight'
import { ListAndCode } from './ListAndCode'
import { useCopy } from './useCopy'

const ROW = 19
const NONE: CodeDifferenceLine[] = []
type View = Extract<CodeView, { show: 'compare' }>

/** What is different between two versions of a project. What can touch signals of the open recording comes first. */
export function Compare({ view, versions, recording, go }: { view: View; versions: CodeVersion[]; recording?: Recording; go: (view: CodeView) => void }) {
  const now = versions.find((x) => x.id === view.id)
  const others = now ? versionsBefore(now, versions) : []
  const old = others.find((x) => x.id === view.before) ?? others[0]
  if (!now || !old) return <Notice tone="warning">There is no other version of this project to compare with.</Notice>
  return (
    <>
      <h3>What has changed in {nameOf(now)}</h3>
      <label className="code-before">Compared with <select value={old.id} onChange={(e) => go({ ...view, before: e.target.value })}>{others.map((x) => <option key={x.id} value={x.id}>{x.version}</option>)}</select></label>
      <Changes key={`${now.id}:${old.id}`} now={now} old={old} recording={recording} go={go} />
    </>
  )
}

function Changes({ now, old, recording, go }: { now: CodeVersion; old: CodeVersion; recording?: Recording; go: (view: CodeView) => void }) {
  const { data, error } = useQuery({ queryKey: ['code-changes', now.id, old.id], queryFn: () => api.codeChanges(now.id, old.id), staleTime: Infinity })
  const links = useQuery({ ...linksOf(now.id, recording?.id ?? ''), enabled: !!recording }).data
  const [text, setText] = useState('')
  const [chosen, setChosen] = useState<CodeChange | null>(null)
  const parts = useMemo(() => {
    const all = (data?.changes ?? []).map((x) => ({ x, signals: signalsIn(x, links ?? []) })).filter(({ x, signals }) => isAbout(x, signals, text))
    const some = all.filter((r) => r.signals.length)
    return some.length ? [{ title: 'With signals of this recording', rows: some }, { title: 'Other changes', rows: all.filter((r) => !r.signals.length) }] : [{ title: '', rows: all }]
  }, [data, links, text])
  if (error) return <Notice tone="error">{error.message}</Notice>
  if (!data) return <Spinner label="Comparing" />
  if (!data.changes.length) return <p className="empty">The code is the same. Only comments or spaces can be different.</p>
  const shown = chosen ?? parts.flatMap((p) => p.rows)[0]?.x
  return (
    <ListAndCode>
      <div className="code-find">
        <input type="search" aria-label="Search the changes" placeholder="Name, file or signal" value={text} onChange={(e) => { setText(e.target.value); setChosen(null) }} />
        <div className="code-hits">
          {parts.map((p) => p.rows.length > 0 && (
            <Fragment key={p.title}>
              {p.title && <h4>{p.title}</h4>}
              {p.rows.map(({ x, signals }) => (
                <button key={`${x.what}:${x.name}:${x.path}:${x.line}:${x.old_line}`} type="button" aria-pressed={x === shown} onClick={() => setChosen(x)}>
                  <b>{x.name}</b><span className={`tag change ${x.kind}`}>{x.kind}</span>
                  <span className="muted small block">{changeSays(x)}</span>
                  {signals.length > 0 && <span className="small block">Signals: {signals.join(', ')}</span>}
                </button>
              ))}
            </Fragment>
          ))}
          {!parts.some((p) => p.rows.length) && <p className="muted">No change has this.</p>}
          {data.more > 0 && <p className="muted small">and {count(data.more, 'more change', 'more changes')}</p>}
        </div>
      </div>
      {shown && <Difference now={now} old={old} change={shown} go={go} />}
    </ListAndCode>
  )
}

function Difference({ now, old, change: x, go }: { now: CodeVersion; old: CodeVersion; change: CodeChange; go: (view: CodeView) => void }) {
  const [whole, setWhole] = useState(false)
  const all = whole && x.kind === 'changed'
  const { data = NONE, error, isFetching } = useQuery({ queryKey: ['code-difference', now.id, old.id, x, all], queryFn: () => api.codeDifference(now.id, old.id, x, all), staleTime: Infinity })
  const box = useRef<HTMLDivElement>(null)
  const lines = useMemo(() => data.map((r) => r.text), [data])
  const { rangeExtractor, selectAll } = useCopy(box, lines)
  const virtual = useVirtualizer({ count: data.length, getScrollElement: () => box.current, estimateSize: () => ROW, overscan: 20, rangeExtractor })
  const longest = useMemo(() => data.reduce((most, r) => Math.max(most, r.text.length + 3 * r.text.split('\t').length), 0), [data])
  const path = x.path || x.old_path
  const comments = useMemo(() => (isCode(path) ? insideComment(data.map((r) => r.text).join('\n')) : null), [data, path])
  // To the change itself: the whole file and a long function begin with much that is the same.
  useEffect(() => {
    const first = data.findIndex((r) => r.mark !== ' ' && (!all || (r.new ?? 0) >= x.line || (r.old ?? 0) >= x.old_line))
    if (first >= 0) virtual.scrollToIndex(Math.max(first - 3, 0), { align: 'start' })
  }, [data, all, x, virtual])
  const at = x.path ? { id: now.id, name: nameOf(now), path: x.path, line: x.line } : { id: old.id, name: nameOf(old), path: x.old_path, line: x.old_line }
  const first = data.find((r) => r.mark === '+')?.new
  return (
    <div className="code-file">
      <div className="code-bar">
        <p className="code-name">{x.path && x.old_path && x.path !== x.old_path ? `${x.old_path} → ${x.path}` : path}</p>
        {x.kind === 'changed' && <label className="check small"><input type="checkbox" checked={whole} onChange={(e) => setWhole(e.target.checked)} /> Whole file</label>}
        <button type="button" onClick={() => go({ show: 'code', ...at, line: x.path && first ? first : at.line })}>Open in the code</button>
      </div>
      {error ? <Notice tone="error">{error.message}</Notice> : !data.length && isFetching && <Spinner label="Comparing" />}
      <div ref={box} className="code-text code-diff" tabIndex={0} role="region" aria-label={`Changes of ${x.name}`} onKeyDown={selectAll}>
        <div style={{ height: virtual.getTotalSize(), minWidth: `calc(${longest}ch + 140px)` }}>
          {virtual.getVirtualItems().map(({ index, start }) => {
            const r = data[index]!, before = data[index - 1]
            const gap = before && (r.new ?? Infinity) > (before.new ?? Infinity) + 1 && (r.old ?? Infinity) > (before.old ?? Infinity) + 1
            return (
              <div key={index} data-row={index + 1} className={`code-line ${r.mark === '+' ? 'plus' : r.mark === '-' ? 'minus' : ''} ${gap ? 'gap' : ''}`} style={{ transform: `translateY(${start}px)` }}>
                <span data-aside>{r.old}</span><span data-aside>{r.new}</span><b data-aside aria-label={r.mark === '+' ? 'New' : r.mark === '-' ? 'Old' : undefined}>{r.mark}</b>
                {comments ? tokens(r.text, comments.has(index)).map((t, i) => (t.kind && t.kind !== 'name' ? <span key={i} className={t.kind}>{t.text}</span> : t.text)) : r.text}
              </div>
            )
          })}
        </div>
      </div>
    </div>
  )
}
