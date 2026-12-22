import { useVirtualizer } from '@tanstack/react-virtual'
import { useMemo, useRef, useState } from 'react'
import type { Group, SignalInfo } from '../../api/types'
import { formatCount } from '../../shared/format'
import { Icon, Notice, Spinner } from '../../shared/ui'
import { DatabaseBar } from '../trace/DatabaseBar'
import { DRAG_TYPE } from '../graph/LegendRow'
import { hint } from './shortcuts'
import { MOST_SIGNALS, useWorkspace } from './store'

type Row = { type: 'group'; group: Group; open: boolean; signals: SignalInfo[] } | { type: 'signal'; group: Group; signal: SignalInfo }

interface Props { measurementId: string; groups?: Group[]; error?: string; canLog: boolean; mine: boolean }

const usable = (signal: SignalInfo, group: Group) => signal.kind === 'numeric' && group.sample_count > 0

export function Explorer({ measurementId, groups, error, canLog, mine }: Props) {
  const [search, setSearch] = useState('')
  const [toggled, setToggled] = useState<Set<string>>(new Set())
  const plotted = useWorkspace((s) => s.signals)
  const { add, remove } = useWorkspace.getState()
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
          <DrawAll items={found} label="Draw all matches" />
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
                  <DrawAll items={row.signals.map((signal) => ({ signal, group: row.group }))} label="Draw all" />
                </div>
              )
            }
            const { signal, group } = row
            const active = plotted[signal.id]
            const possible = usable(signal, group)
            return (
              <button key={signal.id} type="button" className={`signal-row ${active ? 'plotted' : ''}`} style={style} disabled={!possible} draggable={possible && !active}
                aria-pressed={!!active} onClick={() => (active ? remove(signal.id) : add(signal, group))}
                onDragStart={(e) => { e.dataTransfer.setData(DRAG_TYPE, signal.id); e.dataTransfer.effectAllowed = 'move' }}
                title={[signal.name, signal.comment, possible ? (active ? 'Click to remove from the graph' : 'Click to draw, or drag onto a lane') : group.sample_count ? 'This kind of data cannot be drawn' : 'No samples'].filter(Boolean).join('\n')}>
                <i className="mark" style={active ? { background: `var(--series-${active.color + 1})` } : undefined} />
                <span className="name">{signal.name}</span>
                <span className="muted small">{signal.unit}</span>
              </button>
            )
          })}
        </div>
      </div>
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
      title={missing.length > room ? `The graph can show ${MOST_SIGNALS} signals. Search for fewer.` : `Draw ${missing.length} signals in one lane`}>
      {label}
    </button>
  )
}
