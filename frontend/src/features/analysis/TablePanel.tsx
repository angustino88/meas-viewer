import { useQueries, useQuery } from '@tanstack/react-query'
import { useVirtualizer } from '@tanstack/react-virtual'
import { Fragment, type KeyboardEvent, type ReactNode, useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { api } from '../../api/client'
import type { Group, TableRows } from '../../api/types'
import { formatCount, formatSeconds, formatValue } from '../../shared/format'
import { Empty, Notice, Spinner } from '../../shared/ui'
import { signalsOf } from '../workspace/compare'
import { drawn, useDebounced } from '../workspace/data'
import { lockedIn, useWorkspace } from '../workspace/store'
import { colorOf, isOutside, writeValue } from '../workspace/style'
import { ColumnsMenu, type MenuColumn } from '../trace/ColumnsMenu'
import { MenuButton } from './ChosenList'
import { Border } from './RowList'
import { useHiddenSamples, useTable } from './values'
import { resetWidths, useResized } from './widths'

const ROW_NUMBER = 'row'
const ROW = 24
const HEAD = 28
const BLOCK = 200
const MOST_COLUMNS = 50
// Browsers limit the height of an element, so a long table is shown in parts.
const WINDOW = 500_000

/** The recorded samples as rows: one for each sample of one signal, with the values that the others had then. */
export function TablePanel({ measurementId, groups }: { measurementId: string; groups: Group[] }) {
  const { rowsOf, changes, follow } = useTable()
  const { signals, panes, selected, most } = useWorkspace()
  const { hidden } = useHiddenSamples()
  const locked = lockedIn({ panes, most })
  const known = signalsOf(groups)
  const all = panes.flatMap((p) => p.signals).filter((id) => known.has(id) && !locked.has(id))
  const ids = all.slice(0, MOST_COLUMNS)
  const source = rowsOf && ids.includes(rowsOf) ? rowsOf : ids[0]
  if (!source) return <Empty icon="table">The samples of the signals in the graph appear here as a table.</Empty>
  const what = { rows_of: source, changes }
  // The signal that gives the rows is always there.
  const shown = ids.filter((id) => id === source || !hidden.includes(id))
  const toggle = (key: string) => useHiddenSamples.setState({ hidden: hidden.includes(key) ? hidden.filter((x) => x !== key) : [...hidden, key] })
  const columns: MenuColumn[] = [
    { key: ROW_NUMBER, name: 'Row', shown: !hidden.includes(ROW_NUMBER) }, { key: 'time', name: 'Time', shown: true, always: true },
    ...ids.map((id) => ({ key: id, name: signals[id]!.name, about: signals[id]!.group, shown: shown.includes(id), always: id === source || undefined })),
  ]
  const menu = (at: { x: number; y: number }, close: () => void) => <ColumnsMenu columns={columns} at={at} onClose={close} onToggle={toggle} onUsual={() => { useHiddenSamples.setState({ hidden: [] }); resetWidths('samples') }} />
  return (
    <div className="xy">
      <div className="xy-tools">
        <label className="inline">One row for each
          <select value={changes ? 'changes' : 'samples'} aria-label="Rows" onChange={(e) => useTable.setState({ changes: e.target.value === 'changes' })}>
            <option value="samples">sample</option><option value="changes">change</option>
          </select>
        </label>
        <label className="inline">of
          <select className="table-source" value={source} aria-label="Signal that gives the rows" onChange={(e) => useTable.setState({ rowsOf: e.target.value })}>
            {ids.map((id) => <option key={id} value={id}>{signals[id]!.name}</option>)}
          </select>
        </label>
        <label className="check" title="Moves to the row at the active probe"><input type="checkbox" checked={follow} onChange={(e) => useTable.setState({ follow: e.target.checked })} />Link to probe</label>
        <span className="muted small">Gray: no sample at this time, so the last value{all.length + locked.size < panes.flatMap((p) => p.signals).length && '. Signals of compared recordings are not in the table'}{all.length > ids.length && `. Only the first ${MOST_COLUMNS} signals are shown`}</span>
        <div className="tools-end"><MenuButton menu={menu} /></div>
      </div>
      <Rows key={`${source} ${changes}`} measurementId={measurementId} what={what} ids={ids} shown={shown} numbered={!hidden.includes(ROW_NUMBER)} follow={follow} selected={selected} menu={menu} />
    </div>
  )
}

function Rows({ measurementId, what, ids, shown: visible, numbered, follow, selected, menu }: {
  measurementId: string; what: TableRows; ids: string[]; shown: string[]; numbered: boolean; follow: boolean; selected: string[]; menu: (at: { x: number; y: number }, close: () => void) => ReactNode
}) {
  const signals = useWorkspace((s) => s.signals)
  const [menuAt, setMenuAt] = useState<{ x: number; y: number } | null>(null)
  const closeMenu = useCallback(() => setMenuAt(null), [])
  // The widths are kept by the name of the signal, for the next recording.
  const names = [...(numbered ? [ROW_NUMBER] : []), 'time', ...visible.map((id) => `${signals[id]!.group}/${signals[id]!.name}`)]
  const usual = visible.map((id) => `minmax(${Math.min(Math.max((signals[id]!.name.length + signals[id]!.unit.length) * 8 + 44, 96), 240)}px, 1fr)`)
  const text = JSON.stringify([names, [...(numbered ? ['90px'] : []), '150px', ...usual]])
  const [keys, widths] = useMemo(() => { const [keys, widths] = JSON.parse(text) as [string[], string[]]; return [keys, widths.map((width) => ({ width }))] as const }, [text])
  const { columns, resizing } = useResized('samples', keys, widths)
  const body = useRef<HTMLDivElement>(null)
  const [base, setBase] = useState(0)
  const [current, setCurrent] = useState<number | null>(null)
  const wanted = useMemo(() => ids.join(), [ids])
  const block = (n: number) => ({
    queryKey: ['table', measurementId, what.rows_of, what.changes, wanted, n],
    queryFn: ({ signal }: { signal: AbortSignal }) => api.table(measurementId, { ...what, signal_ids: ids, offset: n * BLOCK, limit: BLOCK }, signal),
    staleTime: Infinity,
    gcTime: 60_000,
    retry: false,
    refetchInterval: (q: { state: { data?: Awaited<ReturnType<typeof api.table>> } }) => {
      const d = q.state.data
      return d && (d.status === 'pending' || d.columns.some((c) => c.status === 'pending')) ? 600 : false
    },
  })
  const first = useQuery(block(0))
  const total = first.data?.status === 'ready' ? first.data.total : null
  const shown = Math.min(WINDOW, Math.max((total ?? 0) - base, 0))
  const virtual = useVirtualizer({ count: shown, getScrollElement: () => body.current, estimateSize: () => ROW, overscan: 12, scrollMargin: HEAD, scrollPaddingStart: HEAD })
  const items = virtual.getVirtualItems()
  const from = Math.floor((base + (items[0]?.index ?? 0)) / BLOCK)
  const to = Math.floor((base + (items.at(-1)?.index ?? 0)) / BLOCK)
  const blocks = useQueries({ queries: Array.from({ length: shown ? to - from + 1 : 0 }, (_, i) => block(from + i)) })
  const read = (row: number) => {
    const data = blocks[Math.floor(row / BLOCK) - from]?.data
    const i = row % BLOCK
    return data?.status === 'ready' && i < data.t_ns.length ? { t: data.t_ns[i]!, columns: data.columns, i } : null
  }

  const pending = useRef<{ index: number; align: 'auto' | 'center' } | null>(null)
  function show(row: number, align: 'auto' | 'center' = 'auto') {
    const start = row >= base && row < base + WINDOW ? base : Math.max(0, Math.floor(row / BLOCK) * BLOCK - WINDOW / 2)
    if (start !== base) setBase(start)
    pending.current = { index: row - start, align }
    setCurrent(row)
  }
  useEffect(() => {
    if (pending.current === null || !shown) return
    virtual.scrollToIndex(Math.min(pending.current.index, shown - 1), { align: pending.current.align })
    pending.current = null
  })

  // Follow the active probe once it has come to rest, but not when a row here has moved it.
  const probe = useWorkspace((s) => (s.probeCount && s.probes ? s.probes[s.activeProbe] : null))
  const target = useDebounced(probe, 150)
  const own = useRef<number | null>(null)
  const [problem, setProblem] = useState<string | null>(null)
  useEffect(() => {
    if (!follow || target === null || !total || own.current === target) return
    let stopped = false
    api.tableSeek(measurementId, { ...what, t_ns: Math.round(target) })
      .then((r) => { if (!stopped && r.status === 'ready') { show(r.offset, 'center'); setProblem(null) } })
      .catch((e) => { if (!stopped) setProblem((e as Error).message) })
    return () => { stopped = true }
  }, [target, follow, total])

  function pick(row: number, t: number) {
    setCurrent(row)
    const s = useWorkspace.getState()
    own.current = t
    s.setProbe(s.activeProbe, t)
    useWorkspace.getState().showProbe()
  }
  function onKey(e: KeyboardEvent) {
    const page = Math.max(Math.floor((body.current!.clientHeight - HEAD) / ROW) - 1, 1)
    const by = { ArrowDown: 1, ArrowUp: -1, PageDown: page, PageUp: -page }[e.key]
    if (!by || !total) return
    e.preventDefault()
    const row = Math.min(Math.max((current ?? -1) + by, 0), total - 1)
    show(row)
    const known = read(row)
    if (known) pick(row, known.t)
  }

  if (first.error) return <Notice tone="error">{first.error.message}</Notice>
  if (total === null) return <div className="empty"><Spinner label="Reading the samples" /></div>
  if (!total) return <Empty icon="table">{signals[what.rows_of]?.name} has no samples in this recording.</Empty>
  const failed = problem ?? blocks.find((b) => b.error)?.error?.message
  // Every row has the same width, or its columns would not stand below each other.
  const style = { gridTemplateColumns: columns.map((c) => c.width).join(' '), minWidth: columns.reduce((sum, c) => sum + parseFloat(/[\d.]+px/.exec(c.width)![0]), 0) }
  const before = numbered ? 2 : 1
  return (
    <>
      {failed && <Notice tone="error">{failed}</Notice>}
      <div className="value-table" ref={body} role="grid" aria-label="Samples" aria-rowcount={total + 1} tabIndex={0} onKeyDown={onKey}>
        <div className="value-row head" role="row" style={{ ...style, height: HEAD }} onContextMenu={(e) => { e.preventDefault(); setMenuAt({ x: e.clientX, y: e.clientY }) }}>
          {numbered && <span role="columnheader"><span>Row</span><Border name="Row" at={0} resizing={resizing} rows=".value-row:not(.head)" /></span>}
          <span role="columnheader"><span>Time (s)</span><Border name="Time (s)" at={before - 1} resizing={resizing} rows=".value-row:not(.head)" /></span>
          {visible.map((id, k) => {
            const s = signals[id]!
            return (
              <span key={id} role="columnheader" className={selected.includes(id) ? 'on' : ''} title={`${s.name}\n${s.group}`}>
                <span><i className="swatch" style={{ background: colorOf(s) }} />{s.name}{s.unit && <small> {s.unit}</small>}</span>
                <Border name={s.name} at={before + k} resizing={resizing} rows=".value-row:not(.head)" />
              </span>
            )
          })}
        </div>
        <div role="presentation" style={{ height: virtual.getTotalSize(), minWidth: style.minWidth, position: 'relative' }}>
          {items.map(({ index, start }) => {
            const row = base + index
            const r = read(row)
            return (
              <div key={row} role="row" aria-rowindex={row + 2} aria-selected={row === current} className={`value-row ${row === current ? 'active' : ''}`} style={{ ...style, height: ROW, transform: `translateY(${start - HEAD}px)` }} onClick={() => r && pick(row, r.t)}>
                {numbered && <span role="gridcell" className="right muted">{formatCount(row + 1)}</span>}
                <span role="gridcell" className="right">{r ? formatSeconds(r.t) : ''}</span>
                {visible.map((id) => {
                  const s = signals[id]!
                  const c = r?.columns[ids.indexOf(id)] // all are read, so that a hidden one is there at once
                  if (!r || c?.status !== 'ready') return <span key={id} role="gridcell" className="right muted">{!r || c?.status === 'pending' ? '…' : '–'}</span>
                  const v = c.values[r.i]!
                  const table = s.value_table ?? drawn.get(id)?.value_table
                  const text = v === null ? '–' : table?.[v] ?? writeValue(v, s.style.format, formatValue(v))
                  return <span key={id} role="gridcell" className={`right ${c.fresh[r.i] ? '' : 'muted'} ${isOutside(s.style, v) ? 'outside' : ''}`} title={text.length > 14 ? text : undefined}>{text}</span>
                })}
              </div>
            )
          })}
        </div>
      </div>
      {menuAt && <Fragment key={`${menuAt.x}/${menuAt.y}`}>{menu(menuAt, closeMenu)}</Fragment>}
      <footer className="table-foot muted small">
        {formatCount(total)} rows
        {total > WINDOW && (
          <>
            , {formatCount(base + 1)} to {formatCount(base + shown)} can be scrolled
            <button type="button" className="link" disabled={!base} onClick={() => { setBase(Math.max(base - WINDOW / 2, 0)); body.current!.scrollTo({ top: 0 }) }}>Earlier</button>
            <button type="button" className="link" disabled={base + shown >= total} onClick={() => { setBase(base + WINDOW / 2); body.current!.scrollTo({ top: 0 }) }}>Later</button>
          </>
        )}
      </footer>
    </>
  )
}
