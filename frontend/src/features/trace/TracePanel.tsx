import { useQueries, useQuery } from '@tanstack/react-query'
import { useVirtualizer } from '@tanstack/react-virtual'
import { type KeyboardEvent, useEffect, useRef, useState } from 'react'
import { api } from '../../api/client'
import type { DecodedValue, Frame, Group, Measurement, TraceFilter } from '../../api/types'
import { formatCanId, formatCount, formatSeconds, formatValue, parseSeconds } from '../../shared/format'
import { Icon, Notice, Spinner } from '../../shared/ui'
import { useDebounced } from '../workspace/data'
import { useWorkspace } from '../workspace/store'

const ROW = 23
const BLOCK = 200
// Browsers limit the height of an element, so a long trace is shown in parts.
const WINDOW = 500_000
const NO_FILTER: TraceFilter = { channel: null, direction: null, errorsOnly: false, search: '' }

export function TracePanel({ m, groups, shown: visible }: { m: Measurement; groups: Group[]; shown: boolean }) {
  const [filter, setFilter] = useState(NO_FILTER)
  const applied = useDebounced(filter, 250)
  const [base, setBase] = useState(0)
  const [open, setOpen] = useState<Set<number>>(new Set())
  const [selected, setSelected] = useState<number | null>(null)
  const [follow, setFollow] = useState(true)
  const [goto, setGoto] = useState('')
  const [message, setMessage] = useState<string | null>(null)
  const body = useRef<HTMLDivElement>(null)
  const { probes, activeProbe, dragging } = useWorkspace()

  const channels = useQuery({ queryKey: ['can-channels', m.id], queryFn: () => api.canChannels(m.id), staleTime: Infinity })
  const count = useQuery({
    queryKey: ['frames', m.id, 'count', applied],
    queryFn: ({ signal }) => api.frameCount(m.id, applied, signal),
    staleTime: Infinity,
  })
  const total = count.data?.count ?? 0
  const shown = Math.min(WINDOW, Math.max(total - base, 0))

  const virtual = useVirtualizer({ count: shown, getScrollElement: () => body.current, estimateSize: () => ROW, overscan: 10 })
  const items = virtual.getVirtualItems()
  const firstBlock = Math.floor((base + (items[0]?.index ?? 0)) / BLOCK)
  const lastBlock = Math.floor((base + (items.at(-1)?.index ?? 0)) / BLOCK)
  const blocks = useQueries({
    queries: Array.from({ length: shown ? lastBlock - firstBlock + 1 : 0 }, (_, i) => ({
      queryKey: ['frames', m.id, 'rows', applied, firstBlock + i],
      queryFn: ({ signal }: { signal: AbortSignal }) => api.frames(m.id, applied, (firstBlock + i) * BLOCK, BLOCK, signal),
      staleTime: Infinity,
    })),
  })
  const rowAt = (index: number): Frame | undefined => {
    const row = base + index
    return blocks[Math.floor(row / BLOCK) - firstBlock]?.data?.[row % BLOCK]
  }
  const error = count.error ?? blocks.find((b) => b.error)?.error

  useEffect(() => { setBase(0); setOpen(new Set()); body.current?.scrollTo(0, 0) }, [applied])

  const pendingScroll = useRef<number | null>(null)
  function showRow(offset: number) {
    const start = offset >= base && offset < base + WINDOW ? base : Math.max(0, Math.floor(offset / BLOCK) * BLOCK - WINDOW / 2)
    if (start !== base) setBase(start)
    pendingScroll.current = offset - start
  }
  useEffect(() => {
    if (pendingScroll.current === null || !shown) return
    virtual.scrollToIndex(Math.min(pendingScroll.current, shown - 1), { align: 'center' })
    pendingScroll.current = null
  })
  async function seek(t: number) {
    try {
      const { offset } = await api.seek(m.id, applied, t)
      showRow(offset)
      const [frame] = await api.frames(m.id, applied, offset, 1)
      setSelected(frame?.frame ?? null)
      setMessage(null)
    } catch (e) {
      setMessage((e as Error).message)
    }
  }

  // Follow the active probe, but only after it has come to rest.
  const target = useDebounced(probes?.[activeProbe] ?? null, 200)
  const own = useRef<number | null>(null)
  useEffect(() => {
    if (visible && follow && target !== null && !dragging && target !== own.current) seek(target)
  }, [target, follow, dragging, applied, visible])

  function select(row: Frame) {
    setSelected(row.frame)
    if (follow) {
      own.current = row.t_ns // the probe comes to the row, not the other way round
      useWorkspace.getState().setProbe(activeProbe, row.t_ns)
    }
  }
  function toggle(index: number) {
    const row = rowAt(index)
    if (!row || row.error) return
    setOpen((old) => {
      const next = new Set(old)
      if (!next.delete(row.frame)) next.add(row.frame)
      return next
    })
  }
  function onKey(e: KeyboardEvent) {
    const index = items.find((i) => rowAt(i.index)?.frame === selected)?.index
    if (index === undefined) return
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
      const row = rowAt(index + (e.key === 'ArrowDown' ? 1 : -1))
      if (row) { select(row); virtual.scrollToIndex(index + (e.key === 'ArrowDown' ? 1 : -1)) }
    } else if (e.key === 'Enter' || e.key === ' ') toggle(index)
    else return
    e.preventDefault()
  }

  const change = (patch: Partial<TraceFilter>) => setFilter((f) => ({ ...f, ...patch }))
  const filtered = JSON.stringify(applied) !== JSON.stringify(NO_FILTER)

  return (
    <section className="trace" aria-label="CAN trace">
      <div className="trace-tools">
        <label className="search">
          <Icon name="search" />
          <input type="search" placeholder="ID or message name" aria-label="Filter by ID or message name" value={filter.search} onChange={(e) => change({ search: e.target.value })} />
        </label>
        <select aria-label="CAN channel" value={filter.channel ?? ''} onChange={(e) => change({ channel: e.target.value ? Number(e.target.value) : null })}>
          <option value="">All channels</option>
          {channels.data?.map((c) => <option key={c.channel} value={c.channel}>CAN {c.channel}</option>)}
        </select>
        <select aria-label="Direction" value={filter.direction ?? ''} onChange={(e) => change({ direction: (e.target.value || null) as TraceFilter['direction'] })}>
          <option value="">Rx and Tx</option><option value="rx">Rx</option><option value="tx">Tx</option>
        </select>
        <label className="check"><input type="checkbox" checked={filter.errorsOnly} onChange={(e) => change({ errorsOnly: e.target.checked })} />Errors only</label>
        <span className="spacer" />
        <form onSubmit={(e) => {
          e.preventDefault()
          const t = parseSeconds(goto)
          if (t === null) setMessage('Enter a time in seconds, for example 12.5')
          else seek(t)
        }}>
          <input className="goto" aria-label="Go to time in seconds" placeholder="Go to time (s)" value={goto} onChange={(e) => setGoto(e.target.value)} />
        </form>
        <label className="check" title="The trace follows the active probe, and clicking a row moves the probe there">
          <input type="checkbox" checked={follow} onChange={(e) => setFollow(e.target.checked)} />Link to probe
        </label>
        <span className="muted small">{count.isFetching ? 'Counting…' : `${formatCount(total)}${filtered ? ` of ${formatCount(m.frame_count!)}` : ''} frames`}</span>
      </div>
      {total > WINDOW && (
        <div className="trace-window">
          <button type="button" disabled={base === 0} onClick={() => { setBase(Math.max(0, base - WINDOW)); body.current?.scrollTo(0, 0) }}>Earlier</button>
          <span>Rows {formatCount(base + 1)} to {formatCount(base + shown)} of {formatCount(total)}</span>
          <button type="button" disabled={base + WINDOW >= total} onClick={() => { setBase(base + WINDOW); body.current?.scrollTo(0, 0) }}>Later</button>
        </div>
      )}
      {(message || error) && <Notice tone={error ? 'error' : 'warning'}>{error?.message ?? message}</Notice>}
      <div className="trace-row trace-head" aria-hidden="true">
        <span /><span>Time (s)</span><span>Ch</span><span>ID</span><span>Message</span><span>Dir</span><span>Type</span><span>DLC</span><span>Data</span>
      </div>
      <div className="trace-body" ref={body} role="grid" aria-rowcount={total} tabIndex={0} onKeyDown={onKey}>
        <div style={{ height: virtual.getTotalSize(), position: 'relative' }}>
          {items.map((item) => {
            const row = rowAt(item.index)
            const expanded = !!row && open.has(row.frame)
            return (
              <div key={item.key} data-index={item.index} ref={virtual.measureElement} className="trace-item" style={{ transform: `translateY(${item.start}px)` }}>
                {row ? (
                  <div role="row" aria-selected={row.frame === selected} aria-expanded={expanded}
                    className={`trace-row ${row.frame === selected ? 'selected' : ''} ${row.error ? 'is-error' : ''}`}
                    onClick={() => select(row)} onDoubleClick={() => toggle(item.index)}>
                    <button type="button" className="expander" aria-label={expanded ? 'Hide signals' : 'Show signals'} tabIndex={-1}
                      disabled={!row.name || row.error} onClick={(e) => { e.stopPropagation(); toggle(item.index) }}>
                      {row.name && !row.error && <Icon name={expanded ? 'down' : 'right'} size={13} />}
                    </button>
                    <span>{formatSeconds(row.t_ns)}</span>
                    <span>{row.channel}</span>
                    <span title={row.error && row.can_id ? 'As recorded by the logger. It can be wrong when the error was in the identifier itself.' : undefined}>{row.error && !row.can_id ? '' : formatCanId(row.can_id, row.extended)}</span>
                    <span className="message">{row.name}{row.j1939 && <em> {j1939Text(row.j1939)}</em>}</span>
                    <span>{row.rx ? 'Rx' : 'Tx'}</span>
                    <span title={row.error_type ?? undefined}>{frameType(row)}</span>
                    <span>{row.dlc}</span>
                    <span className="data">{row.error_place ? `in the ${row.error_place} ` : ''}{row.data}</span>
                  </div>
                ) : <div className="trace-row loading" />}
                {expanded && <FrameSignals m={m} row={row} groups={groups} />}
              </div>
            )
          })}
        </div>
        {count.data && total === 0 && <p className="empty">No frame matches this filter.</p>}
      </div>
    </section>
  )
}

const hex2 = (n: number) => n.toString(16).toUpperCase().padStart(2, '0')
const j1939Text = (j: NonNullable<Frame['j1939']>) =>
  `PGN ${j.pgn} · from ${hex2(j.source)}${j.destination === null ? '' : ` to ${hex2(j.destination)}`}`

function frameType(row: Frame): string {
  if (row.error) return row.error_type ?? 'Error'
  if (row.remote) return 'Remote'
  if (!row.fd) return 'CAN'
  return ['FD', row.brs && 'BRS', row.esi && 'ESI'].filter(Boolean).join(' ')
}

function FrameSignals({ m, row, groups }: { m: Measurement; row: Frame; groups: Group[] }) {
  const plotted = useWorkspace((s) => s.signals)
  const values = useQuery({ queryKey: ['frames', m.id, 'signals', row.frame], queryFn: () => api.frameSignals(m.id, row.frame), staleTime: Infinity })
  if (values.error) return <Notice tone="error">{values.error.message}</Notice>
  if (!values.data) return <Spinner label="Decoding" />
  if (!values.data.length) return <p className="muted small frame-signals">This frame is too short to contain a signal.</p>

  const name = row.j1939 ? `${row.name} (SA 0x${hex2(row.j1939.source)})` : row.name
  const group = groups.find((g) => g.name === name && g.source === `CAN ${row.channel}`)
  function plot(v: DecodedValue) {
    const signal = group?.signals.find((s) => s.name === v.name)
    if (signal && group) useWorkspace.getState().add(signal, group)
  }
  return (
    <table className="frame-signals">
      <tbody>
        {values.data.map((v) => {
          const signal = group?.signals.find((s) => s.name === v.name)
          return (
            <tr key={v.name}>
              <td>{v.name}</td>
              <td className="right number">{v.text ?? formatValue(v.value)}</td>
              <td className="muted">{v.unit}</td>
              <td className="muted number">raw {v.raw}</td>
              <td>{signal && !plotted[signal.id] && <button type="button" className="link" onClick={() => plot(v)}>Draw</button>}</td>
            </tr>
          )
        })}
      </tbody>
    </table>
  )
}
