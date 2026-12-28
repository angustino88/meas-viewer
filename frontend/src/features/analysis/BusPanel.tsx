import { useQuery, useQueryClient } from '@tanstack/react-query'
import { type ReactNode, useEffect, useMemo, useRef, useState } from 'react'
import { api } from '../../api/client'
import type { BitTiming, BusChannel, BusHealth, BusMessage, BusPdu, Group, TimeRange } from '../../api/types'
import { download } from '../../shared/download'
import { busOf, CAN, channelName, channelShort, ETHERNET } from '../../shared/buses'
import { formatCount, formatLength, formatSeconds } from '../../shared/format'
import { Icon, IconButton, Notice, Spinner } from '../../shared/ui'
import { type BusState, type BusView, type Check, checksOf, type ChecksumOf, DATA, type Finding, findingsOf, gapCount, guessRate, hasOtherCycle, highest, isShortened, type Kind, KINDS, lengthText, loadOf, matches, type MessageRow, messagesOf, NOMINAL, rateText, setLimit, signalOf, timingText, UNKNOWN_CHECKSUM, UNKNOWN_COUNTER, useBus } from './bus'
import { checksTable, csvText, findingsTable, messagesTable } from './busTable'
import { ChosenList, ColumnsButton } from './ChosenList'
import { ChecksumDialog } from './ChecksumDialog'
import { CheckNamesDialog } from './CheckNamesDialog'
import { ManyChecksumsDialog } from './ManyChecksumsDialog'
import type { ManyStart } from './manyChecksums'
import { showRange } from './events'
import { listTable, type TableColumn, useSortedBy } from './listTable'
import { followInTrace, showInTrace, wantsWindow } from '../trace/window'
import { useWorkspace } from '../workspace/store'

const VIEWS: Record<BusView, string> = { findings: 'Findings', checks: 'Counters and CRCs', messages: 'Messages', load: 'Bus load' }

// What each list shows with the filter above it, also for the file.
const chosenFindings = (all: Finding[], bus: BusState) => all.filter((f) => (!bus.kind || f.kind === bus.kind) && matches(f, bus))
const chosenChecks = (all: Check[], bus: BusState) => all.filter((c) => matches({ ...c, name: `${c.message} ${c.signal}` }, bus))
const chosenMessages = (all: MessageRow[], bus: BusState) => all.filter((m) => matches(m, bus))

/** Lost frames, counters, checksums, invalid values, errors and load. The DBC says what is a counter, a checksum or an invalid value. */
export function BusPanel({ measurementId, filename, groups, mine }: { measurementId: string; filename: string; groups: Group[]; mine: boolean }) {
  const [naming, setNaming] = useState(false)
  const [many, setMany] = useState<ManyStart | 'empty' | null>(null)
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
  // A display can be from a recording with more channels.
  const elsewhere = bus.channel !== null && data?.status === 'ready' && !data.channels.some((c) => c.channel === bus.channel)
  useEffect(() => { if (elsewhere) useBus.setState({ channel: null }) }, [elsewhere])

  if (query.error) return <Notice tone="error">{query.error.message}</Notice>
  if (data?.status === 'failed') {
    return (
      <Notice tone="error">The frames could not be analyzed: {data.error}{' '}
        <button type="button" className="link" onClick={async () => client.setQueryData(queryKey, await api.busHealth(measurementId, true))}>Try again</button>
      </Notice>
    )
  }
  if (data?.status !== 'ready') return <p className="empty"><Spinner label="Reading all frames" /></p>

  function save(bus: BusHealth) {
    const state = useBus.getState()
    const table = state.view === 'findings' ? findingsTable(chosenFindings(findings, state))
      : state.view === 'checks' ? checksTable(chosenChecks(checksOf(bus), state))
        : messagesTable(chosenMessages(messagesOf(bus, findings), state), bus, state)
    download(new Blob([csvText(table)], { type: 'text/csv' }), `${filename.replace(/\.[^.]*$/, '')}_${state.view === 'checks' ? 'counters' : state.view}.csv`)
  }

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
              <select aria-label="Channel" value={bus.channel ?? ''} onChange={(e) => useBus.setState({ channel: e.target.value ? Number(e.target.value) : null })}>
                <option value="">All channels</option>
                {data.channels.map((c) => <option key={c.channel} value={c.channel}>{channelName(c.channel)}</option>)}
              </select>
            )}
            {bus.view === 'findings' && (
              <select className="kinds" aria-label="Kind of finding" value={bus.kind ?? ''} onChange={(e) => useBus.setState({ kind: (e.target.value || null) as Kind | null })}>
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
        {bus.view !== 'load' && data.messages.every((m) => m.name === null) && <span className="muted small">Attach a DBC or ARXML file to check live counters, checksums and values too.</span>}
        {bus.view === 'findings' && isShortened(data, bus.limit) && <span className="muted small">Only the 100 longest of each kind and message are listed.</span>}
        {bus.view !== 'load' && (
          <div className="tools-end">
            {mine && bus.view === 'checks' && <button type="button" title="One algorithm for the checksums of many messages, or of all" onClick={() => setMany('empty')}>Apply an algorithm</button>}
            {mine && <button type="button" title="Which signals of the databases are live counters and checksums" onClick={() => setNaming(true)}>Counter and CRC names</button>}
            {bus.view === 'findings' ? <ColumnsButton of={FINDINGS} /> : bus.view === 'checks' ? <ColumnsButton of={CHECKS} /> : <ColumnsButton of={MESSAGES} />}
            <IconButton icon="download" label="Save this list as a CSV file" onClick={() => save(data)} />
          </div>
        )}
      </div>
      <CheckNamesDialog open={naming} onClose={() => setNaming(false)} measurementId={measurementId} groups={groups} />
      <ManyChecksumsDialog start={many} onClose={() => setMany(null)} bus={data} measurementId={measurementId} />
      {bus.view === 'findings' && <Findings all={findings} groups={groups} />}
      {bus.view === 'checks' && <Checks bus={data} groups={groups} measurementId={measurementId} mine={mine} onMany={setMany} />}
      {bus.view === 'messages' && <Messages bus={data} findings={findings} />}
      {bus.view === 'load' && <Loads bus={data} />}
    </div>
  )
}

const SHOW: TableColumn = { title: 'Show', name: 'Show and draw', always: true, width: '88px', hint: 'Trace: only this message in the trace, at this time. Draw: adds the signal to the graph and goes to the fault, as a double-click on the row does' }

const Channel = ({ of }: { of: number }) => <span title={channelName(of)}>{channelShort(of)}</span>

const FINDINGS = listTable('findings', {
  show: SHOW,
  start: { title: 'Start (s)', width: '110px', right: true, always: true },
  duration: { title: 'Duration', width: '84px', right: true },
  channel: { title: 'Ch', name: 'Channel', width: '28px', right: true },
  id: { title: 'ID', width: '92px' },
  message: { title: 'Message', width: 'minmax(120px, 260px)' },
  kind: { title: 'Kind', width: '96px' },
  finding: { title: 'Finding', width: 'minmax(260px, 1fr)', always: true },
})

function Findings({ all, groups }: { all: Finding[]; groups: Group[] }) {
  const drawn = useWorkspace((s) => s.signals)
  const bus = useBus()
  const [picked, setPicked] = useState<Finding | null>(null)
  const { rows, sorting } = useSortedBy(FINDINGS, useMemo(() => chosenFindings(all, bus), [all, bus]),
    { duration: (f) => f.end_ns - f.start_ns, id: (f) => f.id || null, message: (f) => (f.id && f.name) || null, kind: (f) => KINDS[f.kind] })
  if (!all.length) return <p className="empty">Nothing unusual was found in what could be checked. The Messages view shows what that is.</p>
  if (!rows.length) return <p className="empty">No finding matches this filter.</p>
  const at = picked ? rows.indexOf(picked) : -1
  return (
    <ChosenList table={FINDINGS} label="Findings" sorting={sorting} count={rows.length} selected={at < 0 ? null : at} pick={(i) => { setPicked(rows[i]!); goTo(rows[i]!.messages, rows[i]!) }}
      {...showing((i) => { const f = rows[i]!; return { ...f, message: f.name, at: f } }, groups, drawn, (i) => setPicked(rows[i]!))}
      cells={(i) => {
        const f = rows[i]!
        return {
          show: '', start: formatSeconds(f.start_ns, 6), duration: f.end_ns > f.start_ns ? formatLength(f.end_ns - f.start_ns) : '–', channel: <Channel of={f.channel} />, id: f.id,
          message: <b title={f.name}>{f.name}</b>, kind: KINDS[f.kind], finding: <span title={f.text}>{f.text}</span>,
        }
      }} />
  )
}

/** A click on a row: the probes go there, and the trace, if it is next to this list. */
function goTo(messages: string[] | null, at: TimeRange | null) {
  if (!at) return
  showRange(at)
  if (messages?.length !== 0) followInTrace(messages, at.start_ns)
}

/** Buttons that show what the row is about in the trace, and draw its signal if it is about one. Both go to the fault. */
function showing(about: (row: number) => { channel: number; message: string; pdu?: boolean; signal?: string; messages: string[] | null; at: TimeRange | null }, groups: Group[], drawn: Record<string, unknown>, pick: (row: number) => void, more?: (row: number) => ReactNode) {
  const find = (row: number) => {
    const { channel, message, signal, pdu } = about(row)
    return signal ? signalOf(channel, message, signal, groups, pdu) : null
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
    const { at, message, messages } = about(row)
    return (
      <>
        <TraceButton name={message} messages={messages} at={at} pick={() => pick(row)} />
        {signal && (drawn[signal.id] ? remove(signal.id, signal.name) : <button type="button" className="link" aria-label={`Draw ${signal.name}`} onClick={() => open(row)}>Draw</button>)}
        {more?.(row)}
      </>
    )
  }
  const remove = (id: string, name: string) => <button type="button" className="link" aria-label={`Remove ${name} from the graph`} onClick={() => useWorkspace.getState().remove(id)}>Remove</button>
  return { open, action }
}

const TraceButton = ({ name, messages, at, pick }: { name: string; messages: string[] | null; at: TimeRange | null; pick: () => void }) => (
  messages?.length === 0 ? null : (
    <button type="button" className="link" aria-label={`Show ${name || 'it'} in the trace`} onClick={(e) => {
      pick()
      if (at) showRange(at)
      showInTrace(messages, at?.start_ns ?? 0, wantsWindow(e))
    }}>Trace</button>
  )
)

const CHECKS = listTable('checks', {
  show: { ...SHOW, width: '148px', hint: `${SHOW.hint}. Formula: how a checksum is calculated` },
  channel: { title: 'Ch', name: 'Channel', width: '28px', right: true },
  id: { title: 'ID', width: '92px' },
  message: { title: 'Message', width: 'minmax(110px, 1fr)' },
  signal: { title: 'Signal', always: true, width: 'minmax(130px, 1fr)' },
  kind: { title: 'Kind', width: '92px' },
  how: { title: 'Checked as', width: 'minmax(110px, 0.8fr)', hint: 'The range of the counter, or the kind of checksum. “per” a multiplexer: each of its values is checked on its own' },
  result: { title: 'Result', always: true, width: 'minmax(220px, 2fr)', hint: 'Click a row to go to the first fault' },
})

function Checks({ bus, groups, measurementId, mine, onMany }: { bus: BusHealth; groups: Group[]; measurementId: string; mine: boolean; onMany: (start: ManyStart) => void }) {
  const [shown, setShown] = useState<ChecksumOf | null>(null)
  const drawn = useWorkspace((s) => s.signals)
  const filter = useBus()
  const [picked, setPicked] = useState<number | null>(null)
  const all = useMemo(() => checksOf(bus), [bus])
  const { rows, sorting } = useSortedBy(CHECKS, useMemo(() => chosenChecks(all, filter), [all, filter]), { id: (c) => c.id, message: (c) => c.message, signal: (c) => c.signal, kind: (c) => KINDS[c.kind] })
  useEffect(() => setPicked(null), [rows])
  if (!all.length) return <p className="empty">No signal of the attached databases is known as a counter or checksum by its name. “Counter and CRC names” can change that.</p>
  if (!rows.length) return <p className="empty">No counter or checksum matches this filter.</p>
  const count = (state: string) => formatCount(rows.filter((c) => c.state === state).length)
  return (
    <>
      <p className="checks-sum small" role="status">{formatCount(rows.length)} signal{rows.length > 1 && 's'}: <b className={count('ok') === '0' ? '' : 'good'}>{count('ok')} OK</b>, <b className={count('wrong') === '0' ? '' : 'error-text'}>{count('wrong')} wrong</b>, <b className={count('lost') === '0' ? '' : 'error-text'}>{count('lost')} with lost frames</b>, <b>{count('unknown')} cannot be checked</b></p>
      <ChosenList table={CHECKS} label="Counters and checksums" sorting={sorting} count={rows.length} selected={picked} pick={(i) => { setPicked(i); goTo(rows[i]!.messages, rows[i]!.first) }}
        {...showing((i) => { const c = rows[i]!; return { ...c, at: c.first } }, groups, drawn, setPicked, (i) => { const c = rows[i]!; return c.checksum && <button type="button" className="link" title="How this checksum is calculated, and another algorithm for it" aria-label={`Algorithm of ${c.signal}`} onClick={() => { setPicked(i); setShown(c.checksum) }}>Algorithm</button> })}
        cells={(i) => {
          const c = rows[i]!
          return {
            show: '', channel: <Channel of={c.channel} />, id: c.id, message: <b title={c.message}>{c.message}</b>, signal: <span title={c.signal}>{c.signal}</span>, kind: KINDS[c.kind], how: <span title={c.how}>{c.how}</span>,
            result: c.state === 'wrong' || c.state === 'lost' ? <b className="error-text" title={c.result}>{c.result}</b> : <span className={c.state === 'unknown' ? 'muted' : 'good'} title={c.result}>{c.result}</span>,
          }
        }} />
      <ChecksumDialog of={shown} onClose={() => setShown(null)} onMany={onMany} measurementId={measurementId} groups={groups} mine={mine} />
    </>
  )
}

const MESSAGES = listTable('bus-messages', {
  show: { title: 'Show', name: 'Show in the trace', always: true, width: '36px', hint: 'Only this message in the trace' },
  channel: { title: 'Ch', name: 'Channel', width: '24px', right: true },
  id: { title: 'ID', width: '80px' },
  message: { title: 'Message', always: true, width: 'minmax(110px, 1fr)' },
  findings: { title: 'Findings', width: '56px', right: true, hint: 'How many findings the list has for this message' },
  frames: { title: 'Frames', width: '60px', right: true },
  cycle: { title: 'Cycle', width: '66px', right: true, hint: 'Average distance of two frames, without gaps' },
  planned: { title: 'Planned', width: '52px', right: true, hint: 'Cycle time that the DBC (GenMsgCycleTime) or the ARXML file gives' },
  jitter: { title: 'Jitter', width: '56px', right: true, hint: 'Standard deviation of the cycle' },
  shortest: { title: 'Shortest', width: '58px', right: true, hint: 'Shortest distance of two frames' },
  longest: { title: 'Longest', width: '58px', right: true, hint: 'Longest distance of two frames. Click a row to go there' },
  gaps: { title: 'Gaps', width: '40px', right: true, hint: 'How often at least the chosen number of frames was missing, while the bus was active' },
  counter: { title: 'Counter', width: '60px', right: true, hint: 'Frames in which the live counter of the database stands still or jumps. “lost”: it is only wrong where frames are missing' },
  checksum: { title: 'Checksum', width: '64px', right: true, hint: 'Frames in which the checksum of the database is wrong' },
  invalid: { title: 'Invalid', width: '46px', right: true, hint: 'Signals with invalid values. This needs a DBC or ARXML file' },
})

const Errors = ({ count, title }: { count: number; title: string }) => <span title={title} className={count ? 'error-text' : 'good'}>{count ? <b>{formatCount(count)}</b> : 'OK'}</span>
/** A file describes the PDUs in frames of Ethernet, which have their own channel, and not these frames. */
const describable = (channel: number) => busOf(channel) !== ETHERNET
const NoDbc = ({ of }: { of: number }) => (!describable(of) ? <span title="Counters and checksums are in the PDUs of these frames">–</span> : <span className="muted" title="No attached DBC or ARXML file has this message">no file</span>)
const NotChecked = ({ names, why, none }: { names: string[]; why: string; none: string }) => (names.length ? <span className="muted" title={`${names.join(', ')}: ${why}`}>unknown</span> : <span title={none}>–</span>)

const noName = (what: string) => `No signal of this message is known as a ${what} by its name. “Counter and CRC names” can change that.`

const sum = (values: number[]) => values.reduce((a, b) => a + b, 0)

function counterCell({ channel, name, counters, dead_counters: dead, unknown_counters }: BusMessage | BusPdu) {
  if (name === null) return <NoDbc of={channel} />
  if (dead.length) return <b className="error-text" title={`${dead.join(', ')} never changes`}>dead</b>
  if (!counters.length) return <NotChecked names={unknown_counters.map((c) => c.signal)} why={`cannot be checked, because ${[...new Set(unknown_counters.map((c) => UNKNOWN_COUNTER[c.reason]))].join('; ')}`} none={noName('live counter')} />
  const title = counters.map((c) => `${c.signal}: byte ${c.byte}, bit ${c.bit}, ${c.length} bits, counts from ${c.low} to ${c.high}`).join('\n')
  const wrong = sum(counters.map((c) => c.stuck.frames + c.jumps.frames))
  const lost = sum(counters.map((c) => c.lost.frames + c.gaps.frames))
  if (!wrong && lost) return <b className="error-text" title={`${title}\nFrames are missing at ${lost} place${lost > 1 ? 's' : ''}`}>{formatCount(lost)} lost</b>
  return <Errors count={wrong} title={title} />
}
function checksumCell({ channel, name, checksums, unknown_checksums, bad_formulas }: BusMessage | BusPdu) {
  if (name === null) return <NoDbc of={channel} />
  if (!checksums.length && bad_formulas.length) return <b className="error-text" title={bad_formulas.map((f) => `${f.signal}: ${f.reason}`).join('\n')}>formula</b>
  if (!checksums.length) return <NotChecked names={unknown_checksums} why={UNKNOWN_CHECKSUM} none={noName('checksum')} />
  const title = checksums.map((c) => `${c.signal}: ${c.name}${c.from_file ? ' (ARXML)' : ''}, byte ${c.byte}${c.size > 1 ? ` to ${c.byte + c.size - 1}` : ''}`).join('\n')
  return <Errors count={sum(checksums.map((c) => c.wrong.frames))} title={title} />
}

function Messages({ bus, findings }: { bus: BusHealth; findings: Finding[] }) {
  const filter = useBus()
  const { limit } = filter
  const [picked, setPicked] = useState<number | null>(null)
  const all = useMemo(() => messagesOf(bus, findings), [bus, findings])
  const { rows, sorting } = useSortedBy(MESSAGES, useMemo(() => chosenMessages(all, filter), [all, filter]), {
    id: (r) => r.id, message: (r) => r.name, findings: (r) => r.findings, frames: (r) => (r.m ?? r.pdu)?.count ?? 0, cycle: (r) => (r.m ?? r.pdu)?.cycle_ns ?? null, planned: (r) => r.cycle_ns, jitter: (r) => r.m?.jitter_ns ?? null,
    shortest: (r) => r.m?.shortest_ns ?? null, longest: (r) => (r.m?.longest ? r.m.longest.end_ns - r.m.longest.start_ns : null), gaps: (r) => r.m && gapCount(r.m, bus, limit), invalid: (r) => (r.m ?? r.pdu)?.invalid.length ?? null,
  })
  useEffect(() => setPicked(null), [rows])
  if (!rows.length) return <p className="empty">No message matches this filter.</p>
  const length = (ns: number | null) => (ns === null ? '–' : formatLength(ns))
  const inside = rows.filter((r) => r.pdu).length
  const never = rows.filter((r) => !r.m).length - inside
  const unknown = rows.filter((r) => r.m && r.name === null && describable(r.channel)).length
  return (
    <>
      <p className="checks-sum small" role="status">
        <b>{formatCount(rows.length - never - inside)} recorded</b>
        {inside > 0 && <>, <b>{formatCount(inside)} PDU{inside > 1 && 's'} in containers</b></>}
        {bus.channels.some((c) => c.never_sent) && <>, <b>{formatCount(unknown)} of them not in a database</b>, <b>{formatCount(never)} only in the database</b></>}
      </p>
      <ChosenList table={MESSAGES} label="Messages" sorting={sorting} count={rows.length} selected={picked} pick={(i) => { setPicked(i); goTo(rows[i]!.messages, rows[i]!.m?.longest ?? null) }}
        action={(i) => { const { name, id, messages } = rows[i]!; return <TraceButton name={name ?? id} messages={messages} at={null} pick={() => setPicked(i)} /> }}
        cells={(i) => {
          const { m, pdu, channel, id, name, cycle_ns, findings: count } = rows[i]!
          const found = count ? <b className="error-text">{formatCount(count)}</b> : '–'
          const invalid = (list: BusMessage['invalid']) => (list.length ? <b className="error-text" title={list.map((s) => s.signal).join(', ')}>{list.length}</b> : '–')
          const row = { show: '', channel: <Channel of={channel} />, id, findings: found, planned: '–', jitter: '–', shortest: '–', longest: '–', gaps: '–', counter: '–', checksum: '–', invalid: '–' }
          const notCyclic = <span className="muted" title="Not sent in a fixed cycle">not cyclic</span>
          if (pdu) {
            return {
              ...row, id: <span title={id}>{id}</span>, message: <b title="A PDU in a container. The other columns are about whole frames">{name}</b>, frames: formatCount(pdu.count),
              cycle: pdu.cycle_ns === null ? notCyclic : length(pdu.cycle_ns), counter: counterCell(pdu), checksum: checksumCell(pdu), invalid: invalid(pdu.invalid),
            }
          }
          const planned = length(cycle_ns)
          if (!m) return { ...row, message: <span className="muted" title="In the database, but not in this recording">{name}</span>, findings: '–', frames: <span className="muted">never</span>, cycle: '–', planned }
          const gaps = gapCount(m, bus, limit)
          return {
            ...row, message: <b title={name ?? undefined}>{name}</b>, frames: formatCount(m.count),
            cycle: m.cycle_ns === null ? notCyclic : hasOtherCycle(m) ? <b className="error-text">{length(m.cycle_ns)}</b> : length(m.cycle_ns), planned, jitter: length(m.jitter_ns),
            shortest: length(m.shortest_ns), longest: length(m.longest && m.longest.end_ns - m.longest.start_ns), gaps: gaps ? <b className="error-text">{formatCount(gaps)}</b> : '–',
            counter: counterCell(m), checksum: checksumCell(m), invalid: invalid(m.invalid),
          }
        }} />
    </>
  )
}

function Loads({ bus }: { bus: BusHealth }) {
  const { rates } = useBus()
  const channels = bus.channels.filter((c) => busOf(c.channel) === CAN)
  const rows = channels.map((c) => {
    const data = c.timing.data?.rate ?? rates[c.channel]?.data ?? 2000
    const nominal = c.timing.nominal?.rate ?? rates[c.channel]?.nominal ?? guessRate(c, bus, data)
    return { c, nominal, data, load: loadOf(c, bus, nominal, data) }
  })
  const unknown = channels.some((c) => c.frames && (!c.timing.nominal || (c.fast_bits && !c.timing.data)))
  // One scale for all channels, so that they can be compared.
  const top = [10, 20, 50, 100].find((x) => x >= Math.max(...rows.map((r) => r.load.peak))) ?? Math.ceil(Math.max(...rows.map((r) => r.load.peak)) / 50) * 50
  const set = (c: BusChannel, rate: { nominal?: number; data?: number }) => useBus.setState({ rates: { ...rates, [c.channel]: { ...rates[c.channel], ...rate } } })
  if (!channels.length) return <p className="empty">The bus load is only calculated for CAN, and this recording has no CAN frames.</p>
  return (
    <div className="loads">
      <p className="muted small">
        {unknown && 'This log does not contain every bit rate, so please check those that can be chosen. '}
        The load is computed for every {formatLength(bus.window_ns)}. {lengthText(channels)}{channels.length < bus.channels.length && ' Only CAN is shown: the logs do not say enough about the other buses.'}
      </p>
      {rows.map(({ c, nominal, data, load }) => (
        <div key={c.channel} className="load">
          <div className="load-facts">
            <strong>CAN {c.channel}</strong>
            {c.timing.nominal ? <Timing label="Bit rate" timing={c.timing.nominal} /> : <Rate label={`Bit rate of CAN ${c.channel}`} options={NOMINAL} value={nominal} set={(rate) => set(c, { nominal: rate })} />}
            {c.fast_bits && (c.timing.data ? <Timing label="Data" timing={c.timing.data} /> : <Rate label={`Data bit rate of CAN ${c.channel}`} options={DATA} value={data} set={(rate) => set(c, { data: rate })} />)}
            {c.timing.other_frames > 0 && <span className="muted" title="The values are those of most frames">Another bit timing in {formatCount(c.timing.other_frames)} frame{c.timing.other_frames > 1 ? 's' : ''}</span>}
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

/** From the log, so there is nothing to choose. */
const Timing = ({ label, timing }: { label: string; timing: BitTiming }) => (
  <span title={timingText(timing)}>{label} <b>{rateText(timing.rate)}</b>{timing.sample_point !== null && <span className="muted">, sample point {timing.sample_point}%</span>}</span>
)

const Rate = ({ label, options, value, set }: { label: string; options: number[]; value: number; set: (rate: number) => void }) => (
  <select aria-label={label} title={label} value={value} onChange={(e) => set(Number(e.target.value))}>
    {options.map((o) => <option key={o} value={o}>{rateText(o)}</option>)}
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
