import { useVirtualizer } from '@tanstack/react-virtual'
import { useMutation } from '@tanstack/react-query'
import { type MouseEvent, type ReactNode, useEffect, useMemo, useRef, useState } from 'react'
import { api } from '../../api/client'
import type { Group, SignalInfo } from '../../api/types'
import { formatCount } from '../../shared/format'
import { Icon, IconButton, Notice, Spinner } from '../../shared/ui'
import { DatabaseBar } from '../trace/DatabaseBar'
import { dragSignals } from '../graph/LegendRow'
import { type Found, usable } from './compare'
import { reloadGroups } from './groups'
import { hint, run, useLayout } from './shortcuts'
import { type Compared, MOST_SIGNALS, useWorkspace } from './store'
import { colorOf } from './style'

type Item = Found & { recording: string | null }
/** What stands below one heading. All computed signals share one, although each has its own time axis. */
interface Section { id: string; name: string; source: string; title: string; items: Item[] }
type Row = { type: 'section'; section: Section; open: boolean } | ({ type: 'signal' } & Item)

function toSections(groups: Group[], recording: string | null): Section[] {
  const itemsOf = (group: Group) => group.signals.map((signal) => ({ signal, group, recording }))
  const computed = groups.filter((g) => g.kind === 'computed').flatMap(itemsOf)
  const sections = groups.filter((g) => g.kind !== 'computed').map((group): Section => ({
    id: group.id, name: group.name, source: group.source, title: `${group.name}\n${formatCount(group.sample_count)} samples`, items: itemsOf(group),
  }))
  return computed.length ? [{ id: 'computed', name: 'Computed signals', source: '', title: 'Calculated from other signals', items: computed }, ...sections] : sections
}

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
  const [toggled, setToggled] = useState<Set<string>>(new Set())
  const plotted = useWorkspace((s) => s.signals)
  const { add, addMany, remove } = useWorkspace.getState()
  const [chosen, setChosen] = useState<string[]>([])
  const anchor = useRef<string | null>(null)
  useEffect(() => setChosen([]), [search, measurementId, recording])
  const total = groups?.reduce((n, g) => n + g.signals.length, 0) ?? 0
  const list = useRef<HTMLDivElement>(null)
  const removeComputed = useMutation({ mutationFn: (s: SignalInfo) => api.removeComputed(measurementId, s.id), onSuccess: () => reloadGroups(measurementId) })

  const rows = useMemo(() => {
    const words = search.toLowerCase().split(/\s+/).filter(Boolean)
    const sections = toSections(groups ?? [], recording)
    const openByDefault = sections.length <= 12
    const result: Row[] = []
    for (const section of sections) {
      const items = section.items.filter(({ signal: s }) => {
        const text = `${section.source} ${section.name} ${s.name} ${s.unit}`.toLowerCase()
        return words.every((w) => text.includes(w))
      })
      if (words.length && !items.length) continue
      const open = words.length > 0 || (section.id === 'computed' || openByDefault) !== toggled.has(section.id)
      result.push({ type: 'section', section: { ...section, items }, open })
      if (open) result.push(...items.map((item) => ({ type: 'signal' as const, ...item })))
    }
    return result
  }, [groups, recording, search, toggled])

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
    if (toAdd.length === 1) add(toAdd[0]!.signal, toAdd[0]!.group, undefined, recording)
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
      {children}
      {canLog && !compared && <DatabaseBar measurementId={measurementId} mine={mine} />}
      <div className="explorer-tools">
        <label className="search">
          <Icon name="search" />
          <input type="search" placeholder={total ? `Search ${formatCount(total)} signals` : 'Search signals'} aria-label="Search signals" title={hint('search')} value={search} onChange={(e) => setSearch(e.target.value)} />
        </label>
        {mine && !compared && <IconButton icon="formula" label={hint('compute')} disabled={!groups?.length} onClick={() => run('compute')} />}
      </div>
      {found.length > 1 && (
        <div className="found">
          <span>{formatCount(found.length)} matches</span>
          <DrawAll items={found} label="Add all matches" />
        </div>
      )}
      {error && <Notice tone="error">{error}</Notice>}
      {removeComputed.error && <Notice tone="error">{removeComputed.error.message}</Notice>}
      {!groups && !error && <Spinner label="Loading signals" />}
      {groups?.length === 0 && (
        <p className="empty">{compared ? (canLog ? 'Open this recording to attach a DBC file. Then its signals appear here too.' : 'This file has no signals to show.') : canLog ? (mine ? 'Attach a DBC file to see decoded signals. The CAN trace works without one.' : 'The owner has not attached a DBC file yet. The CAN trace works without one.') : 'This file has no signals to show.'}</p>
      )}
      {groups && groups.length > 0 && rows.length === 0 && <p className="empty">No signal matches “{search}”.</p>}
      <div className="signal-list" ref={list}>
        <div style={{ height: virtual.getTotalSize(), position: 'relative' }}>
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
                  <DrawAll items={items} label="Add all" />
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
                  onClick={(e) => choose(e, signal.id)} onDoubleClick={() => { if (!active) add(signal, group, undefined, recording); setChosen([]) }}
                  onKeyDown={(e) => { if (e.key === 'Enter' && toAdd.length) { e.preventDefault(); addChosen() } }}
                  title={[signal.name, signal.formula ? `= ${signal.formula}` : signal.comment, possible ? (active ? 'Already in the graph' : 'Double-click to add it to the graph, or drag it onto a lane') : group.sample_count ? 'This kind of data cannot be drawn' : 'No samples'].filter(Boolean).join('\n')}>
                  <i className="mark" style={active ? { background: colorOf(active) } : undefined} />
                  <span className="name">{signal.name}</span>
                  <span className="muted small">{signal.unit}</span>
                </button>
                {signal.formula && mine && !compared && (
                  <>
                    <IconButton icon="edit" label={`Change the formula of ${signal.name}`} onClick={() => useLayout.setState({ computing: { signal } })} />
                    <IconButton icon="trash" label={`Delete ${signal.name}`} disabled={removeComputed.isPending} onClick={() => { if (confirm(`Delete the computed signal “${signal.name}”?`)) removeComputed.mutate(signal) }} />
                  </>
                )}
                {possible && (
                  <IconButton icon={active ? 'close' : 'plus'} label={active ? `Remove ${signal.name} from the graph` : `Add ${signal.name} to the graph`} onClick={() => (active ? remove(signal.id) : add(signal, group, undefined, recording))} />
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
function DrawAll({ items, label }: { items: Item[]; label: string }) {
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
