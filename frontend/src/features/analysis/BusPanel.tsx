import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useMemo, useRef, useState } from 'react'
import { api } from '../../api/client'
import type { BusChannel, BusHealth, BusMessage, Group, TimeRange } from '../../api/types'
import { formatCanId, formatCount, formatLength, formatSeconds } from '../../shared/format'
import { Icon, Notice, Spinner } from '../../shared/ui'
import { type BusView, checksOf, DATA, type Finding, findingsOf, gapCount, guessRate, highest, isShortened, type Kind, KINDS, loadOf, matches, NOMINAL, setLimit, signalOf, UNKNOWN_CHECKSUM, UNKNOWN_COUNTER, useBus } from './bus'
import { CheckNamesDialog } from './CheckNamesDialog'
import { showRange } from './events'
import { type Column, RowList } from './RowList'
import { useWorkspace } from '../workspace/store'

const VIEWS: Record<BusView, string> = { findings: 'Findings', checks: 'Counters and CRCs', messages: 'Messages', load: 'Bus load' }

/** Lost frames, counters, checksums, invalid values, errors and load. The DBC says what is a counter, a checksum or an invalid value. */
export function BusPanel({ measurementId, groups, mine }: { measurementId: string; groups: Group[]; mine: boolean }) {
  const [naming, setNaming] = useState(false)
  const client = useQueryClient()
  const bus = useBus()
  const queryKey = ['bus', measurementId]
  const query = useQuery({
    queryKey,
    queryFn: () => api.busHealth(measurementId),
    staleTime: Infinity,
    refetchInterval: (q) => (q.state.data?.status === 'pending' ? 800 : false),
  })
  const data = query.data
  const findings = useMemo(() => (data?.status === 'ready' ? findingsOf(data, bus.limit) : []), [data, bus.limit])

  if (query.error) return <Notice tone="error">{query.error.message}</Notice>
  if (data?.status === 'failed') {
    return (
      <Notice tone="error">The CAN frames could not be analyzed: {data.error}{' '}
        <button type="button" className="link" onClick={async () => client.setQueryData(queryKey, await api.busHealth(measurementId, true))}>Try again</button>
      </Notice>
    )
  }
  if (data?.status !== 'ready') return <p className="empty"><Spinner label="Reading all CAN frames" /></p>

  return (
    <div className="bus">
      <div className="trace-tools">
        <div className="segmented" role="group" aria-label="View">
          {Object.entries(VIEWS).map(([key, label]) => (
            <button key={key} type="button" aria-pressed={bus.view === key} onClick={() => useBus.setState({ view: key as BusView })}>
              {label}{key === 'findings' && ` (${formatCount(findings.length)})`}
            </button>
          ))}
        </div>
        {bus.view !== 'load' && (
          <>
            <label className="search">
              <Icon name="search" />
              <input type="search" placeholder={bus.view === 'checks' ? 'ID, message or signal' : 'ID or message name'} aria-label={bus.view === 'checks' ? 'Filter by ID, message or signal name' : 'Filter by ID or message name'} value={bus.search} onChange={(e) => useBus.setState({ search: e.target.value })} />
            </label>
            {data.channels.length > 1 && (
              <select aria-label="CAN channel" value={bus.channel ?? ''} onChange={(e) => useBus.setState({ channel: e.target.value ? Number(e.target.value) : null })}>
                <option value="">All channels</option>
                {data.channels.map((c) => <option key={c.channel} value={c.channel}>CAN {c.channel}</option>)}
              </select>
            )}
            {bus.view === 'findings' && (
              <select aria-label="Kind of finding" value={bus.kind ?? ''} onChange={(e) => useBus.setState({ kind: (e.target.value || null) as Kind | null })}>
                <option value="">All kinds</option>
                {Object.entries(KINDS).map(([key, label]) => <option key={key} value={key}>{label} ({formatCount(findings.filter((f) => f.kind === key).length)})</option>)}
              </select>
            )}
            {bus.view !== 'checks' && <label className="inline" title="How many frames in a row must be missing for a finding. Your choice is remembered.">Report from
              <select value={bus.limit} onChange={(e) => setLimit(Number(e.target.value))}>
                {data.limits.map((n) => <option key={n} value={n}>{n} missing frame{n > 1 ? 's' : ''}</option>)}
              </select>
            </label>}
          </>
        )}
        {bus.view !== 'load' && mine && <button type="button" title="Which signals of the DBC are live counters and checksums" onClick={() => setNaming(true)}>Counter and CRC names</button>}
        {bus.view !== 'load' && data.messages.every((m) => m.name === null) && <span className="muted small">Attach a DBC file to check live counters, checksums and values too.</span>}
        {bus.view === 'findings' && isShortened(data, bus.limit) && <span className="muted small">Only the 100 longest of each kind and message are listed.</span>}
      </div>
      <CheckNamesDialog open={naming} onClose={() => setNaming(false)} groups={groups} />
      {!data.complete && <Notice tone="warning">This file was read by an older version of the viewer. The types of error frames, some error frames and the state of the CAN controller can be missing. Upload it again to see them.</Notice>}
      {bus.view === 'findings' && <Findings all={findings} groups={groups} />}
      {bus.view === 'checks' && <Checks bus={data} groups={groups} />}
      {bus.view === 'messages' && <Messages bus={data} />}
      {bus.view === 'load' && <Loads bus={data} />}
    </div>
  )
}

const GRAPH: Column = { title: 'Graph', width: '52px', hint: 'Draws the signal in the graph and goes to the fault. A double-click on the row does the same' }

const FINDINGS: Column[] = [
  GRAPH,
  { title: 'Start (s)', width: '110px', right: true },
  { title: 'Duration', width: '84px', right: true },
  { title: 'Ch', width: '28px', right: true },
  { title: 'ID', width: '92px' },
  { title: 'Message', width: 'minmax(120px, 260px)' },
  { title: 'Kind', width: '96px' },
  { title: 'Finding', width: 'minmax(260px, 1fr)' },
]

function Findings({ all, groups }: { all: Finding[]; groups: Group[] }) {
  const drawn = useWorkspace((s) => s.signals)
  const { search, channel, kind } = useBus()
  const [picked, setPicked] = useState<Finding | null>(null)
  const rows = useMemo(() => all.filter((f) => (!kind || f.kind === kind) && matches(f, { search, channel })), [all, search, channel, kind])
  if (!all.length) return <p className="empty">Nothing unusual was found in what could be checked. The Messages view shows what that is.</p>
  if (!rows.length) return <p className="empty">No finding matches this filter.</p>
  const at = picked ? rows.indexOf(picked) : -1
  return (
    <RowList label="Findings" columns={FINDINGS} count={rows.length} selected={at < 0 ? null : at} pick={(i) => { setPicked(rows[i]!); showRange(rows[i]!) }}
      {...drawing((i) => { const f = rows[i]!; return { ...f, message: f.name, at: f } }, groups, drawn, (i) => setPicked(rows[i]!))}
      cells={(i) => {
        const f = rows[i]!
        return ['', formatSeconds(f.start_ns, 6), f.end_ns > f.start_ns ? formatLength(f.end_ns - f.start_ns) : '–', f.channel, f.id, <b title={f.name}>{f.name}</b>, KINDS[f.kind], <span title={f.text}>{f.text}</span>]
      }} />
  )
}

/** For rows about one signal: a button that draws it in the graph, and goes to the fault. */
function drawing(about: (row: number) => { channel: number; message: string; signal?: string; at: TimeRange | null }, groups: Group[], drawn: Record<string, unknown>, pick: (row: number) => void) {
  const find = (row: number) => {
    const { channel, message, signal } = about(row)
    return signal ? signalOf(channel, message, signal, groups) : null
  }
  function open(row: number) {
    const found = find(row)
    if (!found) return
    const { at } = about(row)
    pick(row)
    useWorkspace.getState().add(found.signal, found.group)
    if (at) showRange(at)
  }
  function action(row: number) {
    const signal = find(row)?.signal
    if (!signal) return null
    return drawn[signal.id]
      ? <button type="button" className="link" aria-label={`Remove ${signal.name} from the graph`} onClick={() => useWorkspace.getState().remove(signal.id)}>Remove</button>
      : <button type="button" className="link" aria-label={`Draw ${signal.name}`} onClick={() => open(row)}>Draw</button>
  }
  return { open, action }
}

const CHECKS: Column[] = [
  GRAPH,
  { title: 'Ch', width: '28px', right: true },
  { title: 'ID', width: '92px' },
  { title: 'Message', width: 'minmax(110px, 1fr)' },
  { title: 'Signal', width: 'minmax(130px, 1fr)' },
  { title: 'Kind', width: '92px' },
  { title: 'Checked as', width: 'minmax(110px, 0.8fr)', hint: 'The range of the counter, or the kind of checksum. “per” a multiplexer: each of its values is checked on its own' },
  { title: 'Result', width: 'minmax(220px, 2fr)', hint: 'Click a row to go to the first fault' },
]

function Checks({ bus, groups }: { bus: BusHealth; groups: Group[] }) {
  const drawn = useWorkspace((s) => s.signals)
  const { search, channel } = useBus()
  const [picked, setPicked] = useState<number | null>(null)
  const all = useMemo(() => checksOf(bus), [bus])
  const rows = useMemo(() => all.filter((c) => matches({ ...c, name: `${c.message} ${c.signal}` }, { search, channel })), [all, search, channel])
  useEffect(() => setPicked(null), [rows])
  if (!all.length) return <p className="empty">No signal of the DBC files is known as a counter or checksum by its name. “Counter and CRC names” can change that.</p>
  if (!rows.length) return <p className="empty">No counter or checksum matches this filter.</p>
  const count = (state: string) => formatCount(rows.filter((c) => c.state === state).length)
  return (
    <>
      <p className="checks-sum small" role="status">{formatCount(rows.length)} signal{rows.length > 1 && 's'}: <b>{count('ok')} OK</b>, <b className={count('wrong') === '0' ? '' : 'error-text'}>{count('wrong')} wrong</b>, <b className={count('lost') === '0' ? '' : 'error-text'}>{count('lost')} with lost frames</b>, <b>{count('unknown')} cannot be checked</b></p>
      <RowList label="Counters and checksums" columns={CHECKS} count={rows.length} selected={picked} pick={(i) => { setPicked(i); if (rows[i]!.first) showRange(rows[i]!.first!) }}
        {...drawing((i) => { const c = rows[i]!; return { ...c, at: c.first } }, groups, drawn, setPicked)}
        cells={(i) => {
          const c = rows[i]!
          return ['', c.channel, c.id, <b>{c.message}</b>, c.signal, KINDS[c.kind], <span title={c.how}>{c.how}</span>, c.state === 'wrong' || c.state === 'lost' ? <b className="error-text" title={c.result}>{c.result}</b> : <span className={c.state === 'unknown' ? 'muted' : ''} title={c.result}>{c.result}</span>]
        }} />
    </>
  )
}

const MESSAGES: Column[] = [
  { title: 'Ch', width: '28px', right: true },
  { title: 'ID', width: '92px' },
  { title: 'Message', width: 'minmax(120px, 1fr)' },
  { title: 'Frames', width: '72px', right: true },
  { title: 'Cycle', width: '72px', right: true, hint: 'Average distance of two frames, without gaps' },
  { title: 'Jitter', width: '72px', right: true, hint: 'Standard deviation of the cycle' },
  { title: 'Shortest', width: '72px', right: true, hint: 'Shortest distance of two frames' },
  { title: 'Longest', width: '72px', right: true, hint: 'Longest distance of two frames. Click a row to go there' },
  { title: 'Gaps', width: '48px', right: true, hint: 'How often at least the chosen number of frames was missing, while the bus was active' },
  { title: 'Counter', width: '68px', right: true, hint: 'Frames in which the live counter of the DBC stands still or jumps. “lost”: it is only wrong where frames are missing' },
  { title: 'Checksum', width: '68px', right: true, hint: 'Frames in which the checksum of the DBC is wrong' },
  { title: 'Invalid', width: '52px', right: true, hint: 'Signals with invalid values. This needs a DBC' },
]

const Errors = ({ count, title }: { count: number; title: string }) => <span title={title} className={count ? 'error-text' : ''}>{count ? <b>{formatCount(count)}</b> : 'OK'}</span>
const NoDbc = () => <span className="muted" title="No attached DBC file has this message">no DBC</span>
const NotChecked = ({ names, why, none }: { names: string[]; why: string; none: string }) => (names.length ? <span className="muted" title={`${names.join(', ')}: ${why}`}>unknown</span> : <span title={none}>–</span>)

const noName = (what: string) => `No signal of this message is known as a ${what} by its name. “Counter and CRC names” can change that.`

const sum = (values: number[]) => values.reduce((a, b) => a + b, 0)

function counterCell({ name, counters, dead_counters: dead, unknown_counters }: BusMessage) {
  if (name === null) return <NoDbc />
  if (dead.length) return <b className="error-text" title={`${dead.join(', ')} never changes`}>dead</b>
  if (!counters.length) return <NotChecked names={unknown_counters.map((c) => c.signal)} why={`cannot be checked, because ${[...new Set(unknown_counters.map((c) => UNKNOWN_COUNTER[c.reason]))].join('; ')}`} none={noName('live counter')} />
  const title = counters.map((c) => `${c.signal}: byte ${c.byte}, bit ${c.bit}, ${c.length} bits, counts from ${c.low} to ${c.high}`).join('\n')
  const wrong = sum(counters.map((c) => c.stuck.frames + c.jumps.frames))
  const lost = sum(counters.map((c) => c.lost.frames + c.gaps.frames))
  if (!wrong && lost) return <b className="error-text" title={`${title}\nFrames are missing at ${lost} place${lost > 1 ? 's' : ''}`}>{formatCount(lost)} lost</b>
  return <Errors count={wrong} title={title} />
}
function checksumCell({ name, checksums, unknown_checksums }: BusMessage) {
  if (name === null) return <NoDbc />
  if (!checksums.length) return <NotChecked names={unknown_checksums} why={UNKNOWN_CHECKSUM} none={noName('checksum')} />
  const title = checksums.map((c) => `${c.signal}: ${c.name}, byte ${c.byte}${c.size > 1 ? ` to ${c.byte + c.size - 1}` : ''}`).join('\n')
  return <Errors count={sum(checksums.map((c) => c.wrong.frames))} title={title} />
}

function Messages({ bus }: { bus: BusHealth }) {
  const { search, channel, limit } = useBus()
  const [picked, setPicked] = useState<number | null>(null)
  const rows = useMemo(() => bus.messages.map((m) => ({ ...m, id: formatCanId(m.can_id, m.extended) })).filter((m) => matches(m, { search, channel })), [bus, search, channel])
  useEffect(() => setPicked(null), [rows])
  if (!rows.length) return <p className="empty">No message matches this filter.</p>
  const length = (ns: number | null) => (ns === null ? '–' : formatLength(ns))
  return (
    <RowList label="Messages" columns={MESSAGES} count={rows.length} selected={picked} pick={(i) => { setPicked(i); if (rows[i]!.longest) showRange(rows[i]!.longest!) }}
      cells={(i) => {
        const m = rows[i]!
        const gaps = gapCount(m, bus, limit)
        return [
          m.channel, m.id, <b>{m.name}</b>, formatCount(m.count), m.cycle_ns === null ? <span className="muted">not cyclic</span> : length(m.cycle_ns), length(m.jitter_ns),
          length(m.shortest_ns), length(m.longest && m.longest.end_ns - m.longest.start_ns), gaps ? <b className="error-text">{formatCount(gaps)}</b> : '–',
          counterCell(m), checksumCell(m), m.invalid.length ? <b className="error-text" title={m.invalid.map((s) => s.signal).join(', ')}>{m.invalid.length}</b> : '–',
        ]
      }} />
  )
}

function Loads({ bus }: { bus: BusHealth }) {
  const { rates } = useBus()
  const rows = bus.channels.map((c) => {
    const data = rates[c.channel]?.data ?? 2000
    const nominal = rates[c.channel]?.nominal ?? guessRate(c, bus, data)
    return { c, nominal, data, load: loadOf(c, bus, nominal, data) }
  })
  // One scale for all channels, so that they can be compared.
  const top = [10, 20, 50, 100].find((x) => x >= Math.max(...rows.map((r) => r.load.peak))) ?? Math.ceil(Math.max(...rows.map((r) => r.load.peak)) / 50) * 50
  const set = (c: BusChannel, rate: { nominal?: number; data?: number }) => useBus.setState({ rates: { ...rates, [c.channel]: { ...rates[c.channel], ...rate } } })
  return (
    <div className="loads">
      <p className="muted small">A log file does not contain the bit rate, so please check it here. The load is computed for every {formatLength(bus.window_ns)}. Stuff bits are estimated, which can change a value by about a tenth.</p>
      {rows.map(({ c, nominal, data, load }) => (
        <div key={c.channel} className="load">
          <div className="load-facts">
            <strong>CAN {c.channel}</strong>
            <Rate label={`Bit rate of CAN ${c.channel}`} options={NOMINAL} value={nominal} set={(rate) => set(c, { nominal: rate })} />
            {c.fast_bits && <Rate label={`Data bit rate of CAN ${c.channel}`} options={DATA} value={data} set={(rate) => set(c, { data: rate })} />}
            <span>Average <b>{load.average.toFixed(1)}%</b></span>
            <span>Peak <b>{load.peak.toFixed(1)}%</b> <button type="button" className="link" onClick={() => showRange(windowAt(load.peakAt, bus))}>at {formatSeconds(load.peakAt * bus.window_ns, 0)} s</button></span>
            <span>Error frames <b className={c.errors.frames ? 'error-text' : ''}>{formatCount(c.errors.frames)}</b></span>
          </div>
          <LoadChart percent={load.percent} top={top} bus={bus} />
        </div>
      ))}
    </div>
  )
}

const Rate = ({ label, options, value, set }: { label: string; options: number[]; value: number; set: (rate: number) => void }) => (
  <select aria-label={label} title={label} value={value} onChange={(e) => set(Number(e.target.value))}>
    {options.map((o) => <option key={o} value={o}>{o >= 1000 ? `${o / 1000} Mbit/s` : `${o} kbit/s`}</option>)}
  </select>
)

const windowAt = (i: number, { window_ns, duration_ns }: BusHealth) => ({ start_ns: i * window_ns, end_ns: Math.min((i + 1) * window_ns, duration_ns) })

const POINTS = 1000
const HEIGHT = 64

/** Load over the whole recording. A click goes to that time. */
function LoadChart({ percent, top, bus }: { percent: number[]; top: number; bus: BusHealth }) {
  const chart = useRef<HTMLDivElement>(null)
  const [at, setAt] = useState<number | null>(null)
  const windows = bus.duration_ns / bus.window_ns
  const line = useMemo(() => {
    const drawn = highest(percent, POINTS)
    const step = ((percent.length / drawn.length) * POINTS) / windows
    return drawn.map((p, i) => `${i ? 'V' : `M0 `}${(HEIGHT * (1 - p / top)).toFixed(2)}H${Math.min((i + 1) * step, POINTS).toFixed(2)}`).join('')
  }, [percent, top, windows])
  const find = (e: React.PointerEvent) => {
    const box = chart.current!.getBoundingClientRect()
    return Math.min(Math.max(Math.floor(((e.clientX - box.left) / box.width) * windows), 0), percent.length - 1)
  }
  const x = at === null ? 0 : (Math.min(at + 0.5, windows) / windows) * 100
  return (
    <div className="load-chart">
      <span className="load-scale"><span>{top}%</span><span>0%</span></span>
      <div className="load-plot" ref={chart} onPointerMove={(e) => setAt(find(e))} onPointerLeave={() => setAt(null)} onClick={() => { if (at !== null) showRange(windowAt(at, bus)) }}>
        <svg viewBox={`0 0 ${POINTS} ${HEIGHT}`} preserveAspectRatio="none" role="img" aria-label="Bus load over time">
          <path className="area" d={`${line}V${HEIGHT}H0Z`} /><path className="line" d={line} />
        </svg>
        {at !== null && (
          <>
            <i style={{ left: `${x}%` }} />
            <span className={`load-tip ${x > 60 ? 'before' : ''}`} style={{ left: `${x}%` }}><b>{percent[at]!.toFixed(1)}%</b> from {formatSeconds(at * bus.window_ns, 0)} s</span>
          </>
        )}
      </div>
      <span className="load-times"><span>0 s</span><span>{formatSeconds(bus.duration_ns, 1)} s</span></span>
    </div>
  )
}
