import { useVirtualizer } from '@tanstack/react-virtual'
import { type MouseEvent, useEffect, useMemo, useRef, useState } from 'react'
import type { Group, SignalInfo } from '../../api/types'
import { formatCount } from '../../shared/format'
import { Icon, IconButton, Notice, Spinner } from '../../shared/ui'
import { DatabaseBar } from '../trace/DatabaseBar'
import { dragSignals } from '../graph/LegendRow'
import { hint } from './shortcuts'
import { MOST_SIGNALS, useWorkspace } from './store'
import { colorOf } from './style'

type Row = { type: 'group'; group: Group; open: boolean; signals: SignalInfo[] } | { type: 'signal'; group: Group; signal: SignalInfo }

interface Props { measurementId: string; groups?: Group[]; error?: string; canLog: boolean; mine: boolean }

const usable = (signal: SignalInfo, group: Group) => signal.kind === 'numeric' && group.sample_count > 0

export function Explorer({ measurementId, groups, error, canLog, mine }: Props) {
  const [search, setSearch] = useState('')
  const [toggled, setToggled] = useState<Set<string>>(new Set())
  const plotted = useWorkspace((s) => s.signals)
  const { add, addMany, remove } = useWorkspace.getState()
  const [chosen, setChosen] = useState<string[]>([])
  const anchor = useRef<string | null>(null)
  useEffect(() => setChosen([]), [search, measurementId])
  const total = groups?.reduce((n, g) => n + g.signals.length, 0) ?? 0
  const list = useRef<HTMLDivElement>(null)

  const rows = useMemo(() => {
    const words = search.toLowerCase().split(/\s+/).filter(Boolean)
    const openByDefault = (groups?.length ?? 0) <= 12
    const result: Row[] = []
    for (const group of groups ?? []) {
      const signals = group.signals.filter((s) => {
        const text = `${group.source} ${group.name} ${s.name} ${s.unit}`.toLowerCase()
        return words.every((w) => text.includes(w))
      })
      if (words.length && !signals.length) continue
      const open = words.length > 0 || openByDefault !== toggled.has(group.id)
      result.push({ type: 'group', group, open, signals })
      if (open) result.push(...signals.map((signal) => ({ type: 'signal' as const, group, signal })))
    }
    return result
  }, [groups, search, toggled])

  const found = search.trim() ? rows.flatMap((r) => (r.type === 'signal' ? [r] : [])) : []

  const drawable = rows.flatMap((r) => (r.type === 'signal' && usable(r.signal, r.group) ? [r] : []))
  const toAdd = drawable.filter((r) => chosen.includes(r.signal.id) && !plotted[r.signal.id])

  /** As in a file list: Ctrl adds one, Shift selects up to here. */
  function choose(e: MouseEvent, id: string) {
    if (e.shiftKey && anchor.current) {
      const ids = drawable.map((r) => r.signal.id)
      const [from, to] = [ids.indexOf(anchor.current), ids.indexOf(id)].sort((a, b) => a - b)
      return setChosen(ids.slice(Math.max(from!, 0), to! + 1))
    }
    anchor.current = id
    if (e.ctrlKey || e.metaKey) setChosen(chosen.includes(id) ? chosen.filter((x) => x !== id) : [...chosen, id])
    else setChosen([id])
  }

  function addChosen() {
    if (toAdd.length === 1) add(toAdd[0]!.signal, toAdd[0]!.group)
    else addMany(toAdd)
    setChosen([])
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
      {canLog && <DatabaseBar measurementId={measurementId} mine={mine} />}
      <label className="search">
        <Icon name="search" />
        <input type="search" placeholder={total ? `Search ${formatCount(total)} signals` : 'Search signals'} aria-label="Search signals" title={hint('search')} value={search} onChange={(e) => setSearch(e.target.value)} />
      </label>
      {found.length > 1 && (
        <div className="found">
          <span>{formatCount(found.length)} matches</span>
          <DrawAll items={found} label="Add all matches" />
        </div>
      )}
      {error && <Notice tone="error">{error}</Notice>}
      {!groups && !error && <Spinner label="Loading signals" />}
      {groups?.length === 0 && (
        <p className="empty">{canLog ? (mine ? 'Attach a DBC file to see decoded signals. The CAN trace works without one.' : 'The owner has not attached a DBC file yet. The CAN trace works without one.') : 'This file has no signals to show.'}</p>
      )}
      {groups && groups.length > 0 && rows.length === 0 && <p className="empty">No signal matches “{search}”.</p>}
      <div className="signal-list" ref={list}>
        <div style={{ height: virtual.getTotalSize(), position: 'relative' }}>
          {virtual.getVirtualItems().map((item) => {
            const row = rows[item.index]!
            const style = { transform: `translateY(${item.start}px)` }
            if (row.type === 'group') {
              return (
                <div key={row.group.id} className="group-row" style={style}>
                  <button type="button" className="group-name" aria-expanded={row.open} onClick={() => toggleGroup(row.group.id)}
                    title={`${row.group.name}\n${formatCount(row.group.sample_count)} samples`}>
                    <Icon name={row.open ? 'down' : 'right'} size={13} />
                    <span className="name">{row.group.name}</span>
                    {row.group.source && <span className="muted small">{row.group.source}</span>}
                    <span className="muted small count">{row.signals.length}</span>
                  </button>
                  <DrawAll items={row.signals.map((signal) => ({ signal, group: row.group }))} label="Add all" />
                </div>
              )
            }
            const { signal, group } = row
            const active = plotted[signal.id]
            const possible = usable(signal, group)
            return (
              <div key={signal.id} className={`signal-row ${active ? 'plotted' : ''} ${chosen.includes(signal.id) ? 'chosen' : ''}`} style={style} draggable={possible}
                onDragStart={(e) => dragSignals(e, signal.id, chosen)} onDragEnd={(e) => { if (e.dataTransfer.dropEffect !== 'none') setChosen([]) }}>
                <button type="button" className="signal-name" disabled={!possible} aria-pressed={chosen.includes(signal.id)}
                  onClick={(e) => choose(e, signal.id)} onDoubleClick={() => { if (!active) add(signal, group); setChosen([]) }}
                  onKeyDown={(e) => { if (e.key === 'Enter' && toAdd.length) { e.preventDefault(); addChosen() } }}
                  title={[signal.name, signal.comment, possible ? (active ? 'Already in the graph' : 'Double-click to add it to the graph, or drag it onto a lane') : group.sample_count ? 'This kind of data cannot be drawn' : 'No samples'].filter(Boolean).join('\n')}>
                  <i className="mark" style={active ? { background: colorOf(active) } : undefined} />
                  <span className="name">{signal.name}</span>
                  <span className="muted small">{signal.unit}</span>
                </button>
                {possible && (
                  <IconButton icon={active ? 'close' : 'plus'} label={active ? `Remove ${signal.name} from the graph` : `Add ${signal.name} to the graph`} onClick={() => (active ? remove(signal.id) : add(signal, group))} />
                )}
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
    </section>
  )
}

/** Draws signals in one new lane, or removes them when all of them are drawn. */
function DrawAll({ items, label }: { items: { signal: SignalInfo; group: Group }[]; label: string }) {
  const signals = useWorkspace((s) => s.signals)
  const possible = items.filter(({ signal, group }) => usable(signal, group))
  const missing = possible.filter(({ signal }) => !signals[signal.id])
  if (!possible.length) return null
  if (!missing.length) return <button type="button" className="draw-all" onClick={() => possible.forEach(({ signal }) => useWorkspace.getState().remove(signal.id))}>Remove</button>
  const room = MOST_SIGNALS - Object.keys(signals).length
  return (
    <button type="button" className="draw-all" disabled={missing.length > room} onClick={() => useWorkspace.getState().addMany(missing)}
      title={missing.length > room ? `The graph can show ${MOST_SIGNALS} signals. Search for fewer.` : `Add ${missing.length} signals in one lane`}>
      {label}
    </button>
  )
}
