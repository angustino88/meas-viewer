import { useVirtualizer } from '@tanstack/react-virtual'
import { useMutation } from '@tanstack/react-query'
import { type MouseEvent, type ReactNode, useEffect, useMemo, useRef, useState } from 'react'
import { api } from '../../api/client'
import type { Group, SignalInfo } from '../../api/types'
import { formatCount } from '../../shared/format'
import { createSearch, openEnds, useSearchOptions } from '../../shared/search'
import { SearchMenu } from '../../shared/SearchMenu'
import { useHits } from '../../shared/useHits'
import { Icon, IconButton, Notice, Spinner } from '../../shared/ui'
import { useAi } from '../analysis/ai'
import { DatabaseBar } from '../trace/DatabaseBar'
import { dragSignals } from '../graph/LegendRow'
import { AiFind } from './AiFind'
import { usable } from './compare'
import { reloadGroups } from './groups'
import { type Item, listingOf, longest, readItem, toRows } from './rows'
import { hint, run, useLayout } from './shortcuts'
import { type Compared, MOST_SIGNALS, useWorkspace } from './store'
import { colorOf } from './style'
import { SignalsMeter } from '../membership/Membership'

const NONE: Group[] = []

interface Props {
  measurementId: string // of the open recording
  recording?: Compared // the one to list instead of it
  groups?: Group[]
  error?: string
  canLog: boolean
  mine: boolean
  children?: ReactNode // above the list
}

export function Explorer({ measurementId, recording: compared, groups, error, canLog, mine, children }: Props) {
  const recording = compared?.id ?? null
  const [search, setSearch] = useState('')
  const options = useSearchOptions()
  const hasAi = useAi()
  const [toggled, setToggled] = useState<Set<string>>(new Set())
  const plotted = useWorkspace((s) => s.signals)
  const { add, addMany, remove } = useWorkspace.getState()
  const [chosen, setChosen] = useState<string[]>([])
  const anchor = useRef<string | null>(null)
  useEffect(() => setChosen((old) => (old.length ? [] : old)), [search, options, measurementId, recording])
  const total = groups?.reduce((n, g) => n + g.signals.length, 0) ?? 0
  const list = useRef<HTMLDivElement>(null)
  const removeComputed = useMutation({ mutationFn: (s: SignalInfo) => api.removeComputed(measurementId, s.id), onSuccess: () => reloadGroups(measurementId) })

  const { sections, all } = listingOf(groups ?? NONE)
  const pattern = useMemo(() => createSearch(search, options), [search, options])
  const found = useHits(all, useMemo(() => ({ search: pattern, read: readItem }), [pattern]))
  const hits = found.search.empty ? null : found.hits // what is listed now, while a new search may still run
  const loose = !!pattern.anywhere && found.search === pattern.anywhere
  const rows = useMemo(() => toRows(sections, hits, toggled), [sections, hits, toggled])

  const widest = useMemo(() => longest(rows), [rows])

  const isChosen = useMemo(() => new Set(chosen), [chosen])
  const toAdd = useMemo(() => (isChosen.size ? rows.filter((r) => r.type === 'signal').filter((r) => isChosen.has(r.signal.id) && usable(r.signal, r.group) && !plotted[r.signal.id]) : []), [rows, isChosen, plotted])

  /** As in a file list: Ctrl adds one, Shift selects up to here. */
  function choose(e: MouseEvent, id: string) {
    if (e.shiftKey && anchor.current) {
      const ids = rows.flatMap((r) => (r.type === 'signal' && usable(r.signal, r.group) ? [r.signal.id] : []))
      const [from, to] = [ids.indexOf(anchor.current), ids.indexOf(id)].sort((a, b) => a - b)
      return setChosen(ids.slice(Math.max(from!, 0), to! + 1))
    }
    anchor.current = id
    if (e.ctrlKey || e.metaKey) setChosen(chosen.includes(id) ? chosen.filter((x) => x !== id) : [...chosen, id])
    else setChosen([id])
  }

  function addChosen() {
    const { refused } = useWorkspace.getState()
    if (toAdd.length === 1) add(toAdd[0]!.signal, toAdd[0]!.group, undefined, recording)
    else addMany(toAdd.map((x) => ({ ...x, recording })))
    if (useWorkspace.getState().refused === refused) setChosen([])
  }

  const virtual = useVirtualizer({ count: rows.length, getScrollElement: () => list.current, estimateSize: () => 25, overscan: 12 })

  function toggleGroup(id: string) {
    setToggled((old) => {
      const next = new Set(old)
      if (!next.delete(id)) next.add(id)
      return next
    })
  }

  return (
    <section className="explorer" aria-label="Signals">
      {children}
      {canLog && !compared && <DatabaseBar measurementId={measurementId} mine={mine} />}
      <div className="explorer-tools">
        <label className="search">
          <Icon name="search" />
          <input type="search" placeholder={total ? `Search ${formatCount(total)} signals` : 'Search signals'} aria-label="Search signals" aria-invalid={!!pattern.error} spellCheck={false} title={hint('search')} value={search} onChange={(e) => setSearch(e.target.value)} />
        </label>
        <SearchMenu />
        {mine && !compared && <IconButton icon="formula" label={hint('compute')} disabled={!groups?.length} onClick={() => run('compute')} />}
      </div>
      {hasAi && total > 0 && <AiFind key={recording ?? measurementId} measurementId={recording ?? measurementId} recording={recording} text={search} items={all} />}
      {hits && (hits.length > 1 || (hits.length === 1 && (loose || found.more))) && (
        <div className="found">
          <span title={loose ? 'No name fits exactly, so these have it anywhere. Without a * at the end, a name has to end there; without one at the start, it has to start there.' : undefined}>{formatCount(hits.length)} {hits.length === 1 ? 'match' : 'matches'}{found.search.wildcards && ', read as wildcards'}{loose && ', anywhere in the name'}</span>
          {found.more && !found.busy && <button type="button" className="link" title="Also names that go on before or after it, with a * on both sides" onClick={() => setSearch(openEnds(search, options.mode))}>{formatCount(found.more)} more</button>}
          <DrawAll items={hits} recording={recording} label="Add all matches" />
        </div>
      )}
      {error && <Notice tone="error">{error}</Notice>}
      {removeComputed.error && <Notice tone="error">{removeComputed.error.message}</Notice>}
      {!groups && !error && <Spinner label="Loading signals" />}
      {groups?.length === 0 && (
        <p className="empty">{compared ? (canLog ? 'Open this recording to attach a DBC or ARXML file. Then its signals appear here too.' : 'This file has no signals to show.') : canLog ? (mine ? 'Attach a DBC or ARXML file to see decoded signals. The trace works without one.' : 'The owner has not attached a DBC or ARXML file yet. The trace works without one.') : 'This file has no signals to show.'}</p>
      )}
      {groups && groups.length > 0 && rows.length === 0 && !found.busy && <p className={`empty ${pattern.error ? 'error-text' : ''}`} role="status">{pattern.error ?? `No signal matches “${search}”.`}</p>}
      <div className="signal-list" ref={list} aria-busy={found.busy}>
        <div className="rows" style={{ height: virtual.getTotalSize() }}>
          {/* Only the rows in sight exist, so these make the list as wide as its longest names. */}
          {widest.map((text, i) => <i key={i} className="ruler" data-text={text} aria-hidden="true" />)}
          {virtual.getVirtualItems().map((item) => {
            const row = rows[item.index]!
            const style = { transform: `translateY(${item.start}px)` }
            if (row.type === 'section') {
              const { id, name, source, title, items } = row.section
              return (
                <div key={id} className="group-row" style={style}>
                  <button type="button" className="group-name" aria-expanded={row.open} onClick={() => toggleGroup(id)} title={title}>
                    <Icon name={row.open ? 'down' : 'right'} size={13} />
                    <span className="name">{name}</span>
                    {source && <span className="muted small">{source}</span>}
                    <span className="muted small count">{items.length}</span>
                  </button>
                  <DrawAll items={items} recording={recording} label="Add all" />
                </div>
              )
            }
            const { signal, group } = row
            const active = plotted[signal.id]
            const possible = usable(signal, group)
            const computed = !!signal.formula && mine && !compared
            return (
              <div key={signal.id} className={`signal-row ${active ? 'plotted' : ''} ${isChosen.has(signal.id) ? 'chosen' : ''}`} style={style} draggable={possible}
                onDragStart={(e) => dragSignals(e, signal.id, chosen)} onDragEnd={(e) => { if (e.dataTransfer.dropEffect !== 'none') setChosen([]) }}>
                <button type="button" className="signal-name" disabled={!possible} aria-pressed={isChosen.has(signal.id)}
                  onClick={(e) => choose(e, signal.id)} onDoubleClick={() => { if (!active) add(signal, group, undefined, recording); setChosen([]) }}
                  onKeyDown={(e) => { if (e.key === 'Enter' && toAdd.length) { e.preventDefault(); addChosen() } }}
                  title={[signal.name, signal.formula ? `= ${signal.formula}` : signal.comment, signal.origin && `From ${signal.origin}`, possible ? (active ? 'Already in the graph' : 'Double-click to add it to the graph, or drag it onto a lane') : group.sample_count ? 'This kind of data cannot be drawn' : 'No samples'].filter(Boolean).join('\n')}>
                  <i className="mark" style={active ? { background: colorOf(active) } : undefined} />
                  <span className="name">{signal.name}</span>
                  <span className="muted small">{signal.unit}</span>
                </button>
                <span className="actions">
                  {computed && (
                    <IconButton icon="trash" label={`Delete ${signal.name}`} disabled={removeComputed.isPending} onClick={() => { if (confirm(`Delete the computed signal “${signal.name}”?`)) removeComputed.mutate(signal) }} />
                  )}
                  {possible && (
                    <IconButton icon={active ? 'close' : 'plus'} label={active ? `Remove ${signal.name} from the graph` : `Add ${signal.name} to the graph`} onClick={() => (active ? remove(signal.id) : add(signal, group, undefined, recording))} />
                  )}
                  {/* Always visible, and at the end, so that it stays in its place when the others appear. */}
                  {computed && <IconButton icon="edit" className="stays" label={`Change the formula of ${signal.name}`} onClick={() => useLayout.setState({ computing: { signal } })} />}
                </span>
              </div>
            )
          })}
        </div>
      </div>
      {chosen.length > 1 && toAdd.length > 0 && (
        <div className="chosen-bar">
          <span>{chosen.length} selected</span>
          <button type="button" className="primary" onClick={addChosen}>Add {toAdd.length} to the graph</button>
        </div>
      )}
      <SignalsMeter />
    </section>
  )
}

/** Draws signals in one new lane, or removes them when all of them are drawn. */
function DrawAll({ items, recording, label }: { items: Item[]; recording: string | null; label: string }) {
  const signals = useWorkspace((s) => s.signals)
  // More than the graph can show are not needed to know that they are too many.
  const possible = useMemo(() => {
    const some: Item[] = []
    for (const item of items) if (usable(item.signal, item.group) && some.push(item) > 2 * MOST_SIGNALS) break
    return some
  }, [items])
  const missing = useMemo(() => possible.filter(({ signal }) => !signals[signal.id]), [possible, signals])
  if (!possible.length) return null
  if (!missing.length) return <button type="button" className="draw-all" onClick={() => useWorkspace.getState().remove(...possible.map(({ signal }) => signal.id))}>Remove</button>
  const room = MOST_SIGNALS - Object.keys(signals).length
  return (
    <button type="button" className="draw-all" disabled={missing.length > room} onClick={() => useWorkspace.getState().addMany(missing.map((x) => ({ ...x, recording })))}
      title={missing.length > room ? `The graph can show ${MOST_SIGNALS} signals. Search for fewer.` : `Add ${missing.length} signals in one lane`}>
      {label}
    </button>
  )
}
