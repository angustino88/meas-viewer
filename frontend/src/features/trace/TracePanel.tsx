import { keepPreviousData, useQueries, useQuery, useQueryClient } from '@tanstack/react-query'
import { useVirtualizer } from '@tanstack/react-virtual'
import { type KeyboardEvent, type MouseEvent, useCallback, useEffect, useMemo, useReducer, useRef, useState } from 'react'
import { api } from '../../api/client'
import type { Frame, Group, Measurement, TraceColumn, TraceFilter, TraceSort } from '../../api/types'
import { copyText } from '../../shared/clipboard'
import { formatCount, formatSeconds, parseSeconds } from '../../shared/format'
import { Empty, Icon, IconButton, Notice } from '../../shared/ui'
import { useBookmarks } from '../analysis/bookmarks'
import { ColumnsButton } from '../analysis/ChosenList'
import { isLed, useLive } from '../live/state'
import { localStart } from '../workspace/compare'
import { useDebounced } from '../workspace/data'
import { useLayout } from '../workspace/shortcuts'
import { useWorkspace } from '../workspace/store'
import { byteCount } from './bytes'
import { COLUMNS, rowText, split, TRACE, useColumns } from './columns'
import { ExportFrames } from './ExportFrames'
import { FilterMenu } from './FilterMenu'
import { FixedTrace } from './FixedTrace'
import { CompareFrames } from './CompareFrames'
import { marksOf, openMark } from './marks'
import { choiceText, keyOf } from './messages'
import { MessagesDialog } from './MessagesDialog'
import { readPattern } from './pattern'
import { isPicked, MOST_COPIED, pickedCount, type Rows, span, tableText, togglePicked } from './picked'
import { pinFilter, withPins } from './pins'
import type { Place } from './place'
import { revealBytes } from './reveal'
import { rowHeight } from './rowHeight'
import { type MenuAt, RowMenu } from './RowMenu'
import { nextSort } from './sort'
import { changeFilter, changePlace, changeSorting, NO_FILTER, toggled, type TracePlace, useTrace, useTracePlace } from './state'
import { windowOf } from '../../shared/windows'
import { BackButton } from './TraceWindow'
import { canExpand, FrameDetails, idLength, nameLength, TraceRow, TraceSheet } from './TraceRow'

const ROW = 23
const HEAD = 26 // the header scrolls sideways with the rows, so it is in the same element
const BLOCK = 200
// Browsers limit the height of an element, so a long trace is shown in parts.
const WINDOW = 500_000
const NO_ROWS: Frame[] = []

export function TracePanel({ m, groups, shown: visible }: { m: Measurement; groups: Group[]; shown: boolean }) {
  const start = localStart(m)
  const { fixed, filter, typed, onlyFound, sorting, follow } = useTrace()
  const [choosing, setChoosing] = useState(false)
  const [found, setFound] = useState<{ row: Frame; number: number | null; pdu: string | null } | null>(null) // number: of the bytes that were found
  const [menu, setMenu] = useState<MenuAt & { other: Frame | null; among: boolean } | null>(null)
  const closeMenu = useCallback(() => setMenu(null), [])
  const [place, setPlace] = useState<Place | null>(null) // of the signal that was clicked
  const [compared, setCompared] = useState<[Frame, Frame] | null>(null)
  const pattern = useMemo(() => readPattern(typed), [typed])
  const data = onlyFound ? pattern.text : ''
  // By its content: a display or a session can bring the same filter again, which must not move the rows.
  const filterText = JSON.stringify({ ...filter, data })
  const applied = useDebounced(useMemo((): TraceFilter => JSON.parse(filterText), [filterText]), 250)
  // A row in fixed position stays, also when its data does not change.
  const inView = useMemo(() => (fixed ? { ...applied, changed: '' as const } : applied), [applied, fixed])
  const bookmarks = useBookmarks(m.id).data
  const [base, setBase] = useState(0)
  const open = useTracePlace((s) => s.place.open)
  const wanted = useTracePlace((s) => s.wanted)
  // In a session, the trace goes where that of the one with control is, and not to the probe by itself.
  const led = useLive(isLed)
  const byHand = useRef(false) // scrolled by this person, since then
  const turn = useRef(0) // the last one to say where to go wins
  const [selected, setSelected] = useState<Frame | null>(null)
  const [marked, setMarked] = useState<Frame | null>(null) // the second row, with Shift
  const [several, setSeveral] = useState<Rows>([]) // more than the selected row, with Shift or Ctrl
  const ends = useRef<{ from: number; to: number } | null>(null) // of the selection with Shift. null: the row is not known with this filter
  const [exporting, setExporting] = useState(false)
  const client = useQueryClient()
  const sortText = JSON.stringify(sorting.all)
  const sort = useMemo((): TraceSort => JSON.parse(sortText), [sortText])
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
  const bytes = useDebounced(pattern.text, 250)
  const hits = useQuery({
    queryKey: ['frames', m.id, 'count', { ...inView, data: bytes }],
    queryFn: ({ signal }) => api.frameCount(m.id, { ...inView, data: bytes }, signal),
    enabled: !!bytes,
    staleTime: Infinity,
  })
  const shown = Math.min(WINDOW, Math.max(total - base, 0))

  const virtual = useVirtualizer<HTMLDivElement, HTMLElement>({ count: shown, getScrollElement: () => body.current, estimateSize: () => ROW, measureElement: rowHeight, overscan: 10, scrollMargin: HEAD, scrollPaddingStart: HEAD })
  const items = virtual.getVirtualItems()
  const firstBlock = Math.floor((base + (items[0]?.index ?? 0)) / BLOCK)
  const lastBlock = Math.floor((base + (items.at(-1)?.index ?? 0)) / BLOCK)
  const blocks = useQueries({
    queries: Array.from({ length: shown ? lastBlock - firstBlock + 1 : 0 }, (_, i) => ({
      queryKey: ['frames', m.id, 'rows', applied, sort, firstBlock + i],
      queryFn: ({ signal }: { signal: AbortSignal }) => api.frames(m.id, applied, sort, (firstBlock + i) * BLOCK, BLOCK, signal),
      staleTime: Infinity,
    })),
  })
  const rowAt = (index: number): Frame | undefined => {
    const row = base + index
    return blocks[Math.floor(row / BLOCK) - firstBlock]?.data?.[row % BLOCK]
  }
  // Only ever wider, so that scrolling down does not move the data sideways.
  const [longest, setLongest] = useState(8)
  const seen = Math.max(...items.map((i) => byteCount(rowAt(i.index)?.data ?? '')))
  if (seen > longest) setLongest(seen)
  const [names, setNames] = useState(0)
  const longestName = Math.max(0, ...items.map((i) => nameLength(rowAt(i.index))))
  if (longestName > names) setNames(longestName)
  const [ids, setIds] = useState(0)
  const longestId = Math.max(0, ...items.map((i) => idLength(rowAt(i.index))))
  if (longestId > ids) setIds(longestId)

  const listed = useRef({ applied, sort })
  useEffect(() => { // other rows. Not when the trace has just come here, from or into its own window
    if (listed.current.applied === applied && listed.current.sort === sort) return
    listed.current = { applied, sort }
    ends.current = null
    setSeveral([])
    setMarked(null)
    setBase(0)
    if (!led) changePlace({ open: [] })
    body.current?.scrollTo({ top: 0 })
  }, [applied, sort])

  const scrolling = useRef<ReturnType<typeof setTimeout>>(undefined)
  useEffect(() => () => clearTimeout(scrolling.current), [])
  function onScroll() {
    clearTimeout(scrolling.current)
    scrolling.current = setTimeout(() => {
      if (!body.current?.clientHeight || (isLed() && !byHand.current)) return
      const at = body.current.scrollTop + body.current.clientHeight / 2
      const item = virtual.getVirtualItems().filter((i) => i.start <= at).at(-1)
      if (item) changePlace({ middle: latestBase.current + item.index })
    }, 150)
  }
  const latestBase = useRef(base)
  latestBase.current = base

  const pendingScroll = useRef<number | null>(null)
  const align = useRef<'center' | 'start'>('center')
  function showRow(offset: number, to: 'center' | 'start' = 'center') {
    align.current = to
    const start = offset >= base && offset < base + WINDOW ? base : Math.max(0, Math.floor(offset / BLOCK) * BLOCK - WINDOW / 2)
    if (start !== base) setBase(start)
    pendingScroll.current = offset - start
    again()
  }
  const [, again] = useReducer((x: number) => x + 1, 0)
  useEffect(() => {
    if (pendingScroll.current === null || !shown) return
    virtual.scrollToIndex(Math.min(pendingScroll.current, shown - 1), { align: align.current })
    pendingScroll.current = null
  })
  async function seek(t: number) {
    const mine = ++turn.current
    byHand.current = true
    try {
      const { offset } = await api.seek(m.id, applied, sort, t)
      if (mine !== turn.current) return
      showRow(offset)
      const [frame] = await api.frames(m.id, applied, sort, offset, 1)
      if (mine !== turn.current) return
      choose(frame ?? null, offset)
      setMarked(null)
      setMessage(null)
    } catch (e) {
      setMessage((e as Error).message)
    }
  }

  function choose(frame: Frame | null, row: number) {
    setSelected(frame)
    setSeveral([])
    ends.current = frame && { from: row, to: row }
    changePlace(frame ? { selected: { row, frame: frame.frame }, middle: row } : { selected: null })
  }

  // Follow the active probe, but only after it has come to rest.
  const target = useDebounced(probes?.[activeProbe] ?? null, 200)
  const own = useRef<number | null>(null)
  useEffect(() => {
    if (visible && !fixed && follow && target !== null && !dragging && target !== own.current && !led) seek(target)
  }, [target, follow, dragging, applied, visible, fixed])

  // As in the window of somebody else, once the same rows are there.
  const settled = !!count.data && JSON.stringify(applied) === filterText
  useEffect(() => {
    if (!wanted || !visible || fixed || !settled) return
    useTracePlace.setState({ wanted: null })
    void goThere(wanted)
  }, [wanted, visible, fixed, settled, applied, sort])
  async function goThere({ middle, selected, open }: TracePlace) {
    const probe = useWorkspace.getState().probes?.[activeProbe] ?? null
    if (middle === null && follow && probe !== null && !led) return seek(probe) // the own trace, that had not been open
    const mine = ++turn.current
    byHand.current = false
    own.current = probe
    // The signals of an open frame can need the whole panel.
    if (total) showRow(Math.min(middle ?? 0, total - 1), selected && selected.row === middle && open.includes(selected.frame) ? 'start' : 'center')
    const [frame] = selected ? await api.frames(m.id, applied, sort, selected.row, 1).catch(() => []) : []
    if (mine !== turn.current) return
    const there = !!frame && frame.frame === selected?.frame
    setSelected(there ? frame : null)
    setSeveral([])
    ends.current = there ? { from: selected!.row, to: selected!.row } : null
    setMarked(null)
  }

  // Fixed position: the bus as it was at the probe, or at a time of its own.
  const ownTime = useTracePlace((s) => s.place.time)
  const setOwnTime = (time: number | null) => changePlace({ time })
  const moment = follow ? target : ownTime
  const latest = useQuery({
    queryKey: ['frames', m.id, 'latest', inView, moment],
    queryFn: ({ signal }) => api.latestFrames(m.id, inView, moment, signal),
    enabled: visible && fixed,
    placeholderData: keepPreviousData,
    staleTime: Infinity,
  })
  // Pinned rows stay with every filter, so they are read without one.
  const pins = useLayout((s) => s.pins)
  const apart = pins.length > 0 && JSON.stringify(inView) !== JSON.stringify(NO_FILTER)
  const forPins = useMemo(() => pinFilter(NO_FILTER, pins), [pins])
  const alone = useQuery({
    queryKey: ['frames', m.id, 'latest', forPins, moment],
    queryFn: ({ signal }) => api.latestFrames(m.id, forPins, moment, signal),
    enabled: visible && fixed && apart,
    placeholderData: keepPreviousData,
    staleTime: Infinity,
  })
  const pinned = (apart ? alone.data : latest.data) ?? NO_ROWS
  const { top, rest } = withPins(latest.data ?? NO_ROWS, pinned, pins)
  const error = hits.error ?? (fixed ? latest.error ?? alone.error : count.error ?? blocks.find((b) => b.error)?.error)

  function goTo(t: number) {
    setMessage(null)
    if (!fixed) seek(t)
    else if (follow) useWorkspace.getState().setProbe(activeProbe, t)
    else setOwnTime(t)
  }

  /** In fixed position it goes on in time, otherwise to the next row. */
  function find(back: boolean) {
    if (!pattern.text) return setMessage(pattern.error)
    let from = selected?.frame
    if (fixed) {
      const now = follow ? probes?.[activeProbe] : ownTime
      from = found && found.row.t_ns === now ? found.row.frame : latest.data?.reduce((n, r) => Math.max(n, r.frame), 0)
    }
    goToNext({ bytes: pattern.text }, from, back)
  }
  function step(row: Frame, back: boolean) {
    const like = keyOf(row)
    // A row in fixed position has only frames with the same value of the multiplexer, or with the same PDU.
    if (like) goToNext({ like, ...(fixed && row.page !== null ? { page: row.page } : {}), ...(row.pdu && row.name ? { pdu: row.name } : {}) }, row.frame, back)
  }
  // Quick presses wait for each other, and go on from where the one before arrived.
  const steps = useRef({ waiting: 0, last: Promise.resolve<Frame | null>(null) })
  function goToNext(what: { bytes: string } | { like: string; pdu?: string }, from: number | undefined, back: boolean) {
    const s = steps.current
    if (s.waiting > 3) return // a key that is held down
    const before = s.waiting++ ? s.last : Promise.resolve(null)
    s.last = before.then((row) => moveToNext(what, row?.frame ?? from, back)).finally(() => { s.waiting-- })
  }
  async function moveToNext(what: { bytes: string } | { like: string; pdu?: string }, from: number | undefined, back: boolean): Promise<Frame | null> {
    const order = fixed ? null : sort
    try {
      const next = await api.find(m.id, inView, order, what, from, back)
      if (!next) { setFound(null); return null }
      setMessage('like' in what && next.count === 1 ? 'There is no other frame of this message in the trace.' : null)
      const [row] = await api.frames(m.id, inView, order, next.offset, 1)
      if (!row) return null
      setFound({ row, number: 'bytes' in what ? next.number : null, pdu: 'like' in what ? what.pdu ?? null : null })
      reveal.current = !fixed && 'bytes' in what
      if (fixed) goTo(row.t_ns)
      else { byHand.current = true; showRow(next.offset); select(row, next.offset) }
      return row
    } catch (e) {
      setMessage((e as Error).message)
      return null
    }
  }
  const reveal = useRef(false)
  useEffect(() => { // as soon as its row is there
    const row = reveal.current && selected?.frame === found?.row.frame && body.current?.querySelector('.trace-row.selected')
    if (!row) return
    reveal.current = false
    revealBytes(body.current!, row)
  })
  const atFound = found && (fixed ? (follow ? target : ownTime) === found.row.t_ns : selected?.frame === found.row.frame)

  function changeSort(by: TraceColumn) {
    const next = nextSort(sort, by)
    changeSorting({ all: next })
    setMessage(null)
  }
  // With another filter, or back in the order of the recording, the trace is where it was. If the probe
  // is somewhere else, the trace goes there instead.
  const wasSorted = useRef(false)
  const columns = useColumns((s) => s.shown)
  useEffect(() => { // no order by a column that is not there
    const kept = (s: TraceSort) => (s && columns.includes(s.by) ? s : null)
    const { all, fixed } = useTrace.getState().sorting
    if (kept(all) !== all || kept(fixed) !== fixed) changeSorting({ all: kept(all), fixed: kept(fixed) })
  }, [columns])
  useEffect(() => {
    if (!led && !sort && selected && (wasSorted.current || !follow || target === own.current)) seek(selected.t_ns)
    wasSorted.current = !!sort
  }, [applied, sort])
  // From another panel: only these messages, at this time. The filter reaches `applied` a moment later.
  const tracing = useLayout((s) => s.tracing)
  const [arriving, setArriving] = useState<{ filter: TraceFilter; t_ns: number } | null>(null)
  useEffect(() => {
    if (!tracing) return
    useLayout.setState({ tracing: null })
    const wanted = { ...NO_FILTER, messages: tracing.messages && { hide: false, keys: tracing.messages } }
    useTrace.setState({ fixed: false, filter: wanted, typed: '', onlyFound: false })
    changeSorting({ all: null })
    choose(null, 0)
    setArriving({ filter: wanted, t_ns: tracing.t_ns })
  }, [tracing])
  useEffect(() => {
    if (!arriving || JSON.stringify(applied) !== JSON.stringify(arriving.filter)) return
    seek(arriving.t_ns)
    setArriving(null)
  }, [arriving, applied])
  useEffect(() => setFound(null), [applied, sort, fixed, pattern]) // its number is another one now

  /** The rows that are copied and exported. */
  const picked: Rows = several.length ? several : selected && ends.current ? span(ends.current.from, ends.current.from) : []
  const pickedRows = pickedCount(picked)
  async function copy() {
    const toast = (text: string) => useLayout.setState({ toast: text })
    if (pickedRows > MOST_COPIED) return toast(`Up to ${formatCount(MOST_COPIED)} rows can be copied. Export has no such limit`)
    try {
      const rows: Frame[] = !pickedRows && selected ? [selected] : [] // its place can be unknown after sorting
      for (const [first, last] of picked) {
        for (let block = Math.floor(first / BLOCK); block * BLOCK <= last; block++) {
          const found = await client.fetchQuery({ queryKey: ['frames', m.id, 'rows', applied, sort, block], queryFn: ({ signal }) => api.frames(m.id, applied, sort, block * BLOCK, BLOCK, signal), staleTime: Infinity })
          rows.push(...found.filter((_, i) => block * BLOCK + i >= first && block * BLOCK + i <= last))
        }
      }
      const shown = split(columns, false).flat()
      const done = await copyText(tableText(shown.map((key) => COLUMNS[key].label), rows.map((row) => rowText(row, shown, start))))
      toast(!done ? 'The browser did not allow to copy' : rows.length === 1 ? 'Row copied' : `${formatCount(rows.length)} rows copied`)
    } catch (e) {
      setMessage((e as Error).message)
    }
  }
  /** With Ctrl, one row more or less. Nothing else moves. */
  function pick(row: Frame, at: number) {
    if (!picked.length) return select(row, at)
    setMarked(null)
    const next = togglePicked(picked, at)
    if (next.length) setSeveral(next)
  }

  /** With Shift, a second row: P1 and P2 go to the two frames, and the time between them is shown. All rows between them are selected. */
  function select(row: Frame, at: number, second = false) {
    if (second && selected && row.frame !== selected.frame) {
      setMarked(row)
      if (ends.current) {
        ends.current.to = at
        setSeveral(span(ends.current.from, at))
      }
      if (follow) {
        const { setProbe } = useWorkspace.getState()
        setProbe('p2', row.t_ns)
        setProbe('p1', selected.t_ns) // the last one is active
        own.current = selected.t_ns
      }
      return
    }
    turn.current++
    choose(row, at)
    setMarked(null)
    if (follow) {
      own.current = row.t_ns // the probe comes to the row, not the other way round
      useWorkspace.getState().setProbe(activeProbe, row.t_ns)
    }
  }
  function openMenu(row: Frame, other: Frame | null, e: MouseEvent, among = false) {
    e.preventDefault()
    setMenu({ row, among, other: other?.frame === row.frame ? null : other, x: e.clientX, y: e.clientY })
  }
  function toggle(index: number) {
    const row = rowAt(index)
    if (!row || !canExpand(row)) return
    changePlace({ open: toggled(open, row.frame), middle: base + index })
  }
  function onKey(e: KeyboardEvent) {
    if ((e.target as Element).closest('.frame-details') && !e.altKey) return // a button there
    const index = items.find((i) => rowAt(i.index)?.frame === selected?.frame)?.index
    if (e.altKey && selected && (e.key === 'ArrowDown' || e.key === 'ArrowUp')) {
      e.preventDefault()
      return step(selected, e.key === 'ArrowUp')
    }
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'c') {
      const text = windowOf(body.current!).getSelection()
      if ((!pickedRows && !selected) || (text && !text.isCollapsed && (e.target as Element).contains(text.anchorNode))) return // a part of a text
      e.preventDefault()
      return void copy()
    }
    if (e.key === 'Escape' && several.length) {
      e.stopPropagation()
      setMarked(null)
      if (ends.current) ends.current.to = ends.current.from
      return setSeveral([])
    }
    if (e.shiftKey && ends.current && (e.key === 'ArrowDown' || e.key === 'ArrowUp')) {
      e.preventDefault()
      const to = ends.current.to + (e.key === 'ArrowDown' ? 1 : -1), row = rowAt(to - base)
      if (!row) return
      select(row, to, true)
      return virtual.scrollToIndex(to - base)
    }
    if (index === undefined) return
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
      const row = rowAt(index + (e.key === 'ArrowDown' ? 1 : -1))
      if (row) { select(row, base + index + (e.key === 'ArrowDown' ? 1 : -1)); virtual.scrollToIndex(index + (e.key === 'ArrowDown' ? 1 : -1)) }
    } else if (e.key === 'Enter' || e.key === ' ') toggle(index)
    else return
    e.preventDefault()
  }

  const hand = () => { byHand.current = true }

  // A display can be from a recording with more channels.
  const elsewhere = filter.channel !== null && !!channels.data && !channels.data.some((c) => c.channel === filter.channel)
  useEffect(() => { if (elsewhere) changeFilter({ channel: null }) }, [elsewhere])

  const change = changeFilter
  const filtered = JSON.stringify(applied) !== JSON.stringify(NO_FILTER)

  return (
    <section className="trace" aria-label="Trace">
      <div className="trace-tools">
        <div className="segmented" role="group" aria-label="Rows of the trace">
          <button type="button" aria-pressed={!fixed} title="Every frame in the order of the recording" onClick={() => useTrace.setState({ fixed: false })}>Chronological</button>
          <button type="button" aria-pressed={fixed} title="One row per ID with its last frame at the probe, and one for each value of a multiplexer" onClick={() => useTrace.setState({ fixed: true })}>Fixed position</button>
        </div>
        <label className="search">
          <Icon name="search" />
          <input type="search" placeholder="IDs or names" title={'Several with a comma: 0x100, Vehicle*\nOf FlexRay the slot, such as 23, and of Ethernet the protocol or port, such as UDP or 30490\nA * stands for any text, a ? for one character'} aria-label="Filter by ID or message name" value={filter.search} onChange={(e) => change({ search: e.target.value })} />
        </label>
        <span className="messages-button">
          <button type="button" className={filter.messages ? 'on' : ''} title="Choose which messages the trace shows" onClick={() => setChoosing(true)}>{choiceText(filter.messages)}</button>
          {filter.messages && <IconButton icon="close" label="Show all messages" onClick={() => change({ messages: null })} />}
        </span>
        <select aria-label="Channel" value={filter.channel ?? ''} onChange={(e) => change({ channel: e.target.value ? Number(e.target.value) : null })}>
          <option value="">All channels</option>
          {channels.data?.map((c) => <option key={c.channel} value={c.channel}>{c.name}</option>)}
        </select>
        <FilterMenu filter={filter} fixed={fixed} />
        <form className="find-data" role="search" onSubmit={(e) => { e.preventDefault(); find(false) }}>
          <label className="search">
            <Icon name="search" />
            <input type="search" placeholder="Bytes: 8B ?? 30" aria-label="Find bytes in the data" aria-invalid={!!pattern.error} spellCheck={false}
              title={'Bytes in the data, in hex. ?? is any byte\n2: 8B finds 8B at byte 2, counted from 0\nEnter goes to the next frame, Shift+Enter to the one before'}
              value={typed} onChange={(e) => useTrace.setState({ typed: e.target.value, ...(e.target.value.trim() ? {} : { onlyFound: false }) })}
              onKeyDown={(e) => { if (e.key === 'Enter' && e.shiftKey) { e.preventDefault(); find(true) } }} />
          </label>
          {pattern.error && <span className="small muted" role="status">Hex bytes, such as 8B 30</span>}
          {pattern.text && (
            <>
              <IconButton icon="up" label="Frame before with these bytes" disabled={!hits.data?.count} onClick={() => find(true)} />
              <IconButton icon="down" label="Next frame with these bytes" disabled={!hits.data?.count} onClick={() => find(false)} />
              <span className="small" role="status">{!hits.data ? 'Searching…' : `${atFound && found.number !== null ? `${formatCount(found.number)} of ` : ''}${formatCount(hits.data.count)} found`}</span>
              <label className="check"><input type="checkbox" checked={onlyFound} onChange={(e) => useTrace.setState({ onlyFound: e.target.checked })} />Only these</label>
            </>
          )}
        </form>
        <span className="spacer" />
        <form onSubmit={(e) => {
          e.preventDefault()
          const t = parseSeconds(goto)
          if (t === null) setMessage('Enter a time in seconds, for example 12.5')
          else goTo(t)
        }}>
          <input className="goto" aria-label="Go to time in seconds" placeholder="Go to time (s)" value={goto} onChange={(e) => setGoto(e.target.value)} />
        </form>
        <label className="check" title={fixed ? 'The rows show the bus at the active probe' : 'The trace follows the active probe, and clicking a row moves the probe there'}>
          <input type="checkbox" checked={follow} onChange={(e) => { setOwnTime(target); useTrace.setState({ follow: e.target.checked }) }} />Link to probe
        </label>
        {!fixed && marked && selected && <span className="small" title="Between the two chosen rows">Δt <b>{(Math.abs(marked.t_ns - selected.t_ns) / 1e6).toFixed(3)} ms</b> <button type="button" className="link" onClick={() => setCompared([selected, marked])}>Compare</button></span>}
        <div className="tools-end">
          {!fixed && several.length > 0 && <span className="small" role="status">{formatCount(pickedRows)} selected <button type="button" className="link" title="With the columns that are shown, for a table in another program (Ctrl+C)" onClick={() => void copy()}>Copy</button></span>}
          <span className="muted small">{fixed ? `${formatCount(top.length + rest.length)} rows${latest.data && top.length < pins.length ? `, ${pins.length - top.length} pinned without a frame yet,` : ''} at ${moment === null ? 'the end' : `${formatSeconds(moment)} s`}` : count.isFetching ? 'Counting…' : sort && blocks.some((b) => b.isLoading) ? 'Sorting…' : `${formatCount(total)}${filtered ? ` of ${formatCount(m.frame_count!)}` : ''} frames`}</span>
          <button type="button" aria-label="Export frames" title="Save the selected frames, or all in the trace, as CSV, BLF or ASC" onClick={() => setExporting(true)}>Export</button>
          <ColumnsButton of={TRACE} />
          <BackButton />
        </div>
      </div>
      {!fixed && total > WINDOW && (
        <div className="trace-window">
          <button type="button" disabled={base === 0} onClick={() => { hand(); setBase(Math.max(0, base - WINDOW)); body.current?.scrollTo({ top: 0 }) }}>Earlier</button>
          <span>Rows {formatCount(base + 1)} to {formatCount(base + shown)} of {formatCount(total)}</span>
          <button type="button" disabled={base + WINDOW >= total} onClick={() => { hand(); setBase(base + WINDOW); body.current?.scrollTo({ top: 0 }) }}>Later</button>
        </div>
      )}
      {(message || error) && <Notice tone={error ? 'error' : 'warning'}>{error?.message ?? message}</Notice>}
      {fixed && <FixedTrace m={m} groups={groups} rows={latest} pinned={pinned} pins={pins} place={place} onPlace={setPlace} bookmarks={bookmarks} find={pattern.text} found={found?.row ?? null} foundPdu={found?.pdu ?? null} onStep={step} onMenu={openMenu} sort={sorting.fixed} onSort={(by) => changeSorting({ fixed: nextSort(sorting.fixed, by) })} />}
      {/* Only hidden, so that it is still at the same place afterwards. */}
      <div className="trace-body" hidden={fixed} ref={body} role="grid" aria-rowcount={total} tabIndex={0} onScroll={onScroll} onWheel={hand} onPointerDown={hand} onKeyDown={(e) => { hand(); onKey(e) }}>
        <TraceSheet groups={groups} bytes={longest} names={names} ids={ids} sort={sort} onSort={changeSort}>
          <div className="trace-virtual" style={{ height: virtual.getTotalSize() }}>
            {items.map((item) => {
              const row = rowAt(item.index)
              const expanded = !!row && open.includes(row.frame)
              const marks = row && marksOf(row, bookmarks)
              return (
                <div key={item.key} data-index={item.index} ref={virtual.measureElement} className="trace-item" style={{ transform: `translateY(${item.start - HEAD}px)` }}>
                  {row && marks ? (
                    <TraceRow row={row} start={start} place={place} previous={row.previous} find={pattern.text} selected={several.length ? isPicked(several, base + item.index) : row.frame === selected?.frame} marked={row.frame === marked?.frame} expanded={expanded} marks={marks} mine={m.mine} onMark={() => openMark(row, marks.here, m.mine)}
                      onSelect={(e) => { if (e.ctrlKey || e.metaKey) pick(row, base + item.index); else select(row, base + item.index, e.shiftKey) }} onMenu={(e) => openMenu(row, selected, e, isPicked(several, base + item.index))} onToggle={() => toggle(item.index)} />
                  ) : <div className="trace-row loading" />}
                  {row && expanded && <FrameDetails m={m} row={row} previous={row.previous} find={pattern.text} groups={groups} place={place} onPlace={setPlace} />}
                </div>
              )
            })}
          </div>
        </TraceSheet>
        {count.data && total === 0 && (filtered
          ? <Empty icon="filter" action={<button type="button" onClick={() => useTrace.setState({ filter: NO_FILTER, onlyFound: false })}>Show all frames</button>}>No frame matches this filter.</Empty>
          : <Empty icon="frames">There are no frames in this recording.</Empty>)}
      </div>
      <MessagesDialog m={m} open={choosing} choice={filter.messages} onChange={(messages) => change({ messages })} onClose={() => setChoosing(false)} />
      <ExportFrames m={m} open={exporting} onClose={() => setExporting(false)} filter={applied} sort={sort} rows={fixed ? [] : picked} total={total} channels={channels.data?.map((c) => c.channel) ?? []} />
      <CompareFrames m={m} frames={compared} onClose={() => setCompared(null)} />
      {menu && (
        <RowMenu key={`${menu.row.frame}/${menu.x}/${menu.y}`} at={menu} other={menu.other} groups={groups} choice={filter.messages} onChoice={(messages) => change({ messages })}
          fixed={fixed} start={start} onStep={step} onCompare={(a, b) => setCompared([a, b])} several={menu.among ? { count: pickedRows, copy: () => void copy(), save: () => setExporting(true) } : null} onClose={closeMenu} />
      )}
    </section>
  )
}
