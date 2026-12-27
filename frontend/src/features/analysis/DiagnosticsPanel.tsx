import { useQuery, useQueryClient } from '@tanstack/react-query'
import { type FormEvent, type MouseEvent, type ReactNode, useCallback, useEffect, useMemo, useState } from 'react'
import { api } from '../../api/client'
import type { Diagnostics } from '../../api/types'
import { busOf, channelName, channelShort, DOIP } from '../../shared/buses'
import { download } from '../../shared/download'
import { formatCount, formatLength, formatSeconds } from '../../shared/format'
import { Dialog, Icon, IconButton, Notice, Spinner } from '../../shared/ui'
import { csvText } from './busTable'
import { NamesDialog } from './NamesDialog'
import { Details, Message } from './DiagnosticBytes'
import { ABOUT_RESULTS, bytesText, choicesOf, chosenDtcs, chosenExchanges, type DiagnosticResult, diagnosticsTable, type DiagnosticView, DTCS, type DtcFilter, dtcRows, dtcsTable, type Exchange, type ExchangeColumn, exchangeColumns, exchangesOf, linksOf, type Pair, pairsOf, resultCounts, RESULTS, resultText, sidText, sourcesText, useDiagnostics, VIEWS } from './diagnostics'
import { curvesOf } from './didSignals'
import { DtcList } from './DtcList'
import { showRange } from './events'
import { type Column, RowList } from './RowList'
import { useSorted } from './sorting'
import { resetWidths, useResized } from './widths'
import { ColumnsMenu } from '../trace/ColumnsMenu'
import { useLayout } from '../workspace/shortcuts'
import { MOST_SIGNALS, useWorkspace } from '../workspace/store'

/** Requests of a tester and the responses of the ECUs: UDS on CAN and Ethernet. Nothing has to be attached for it. */
export function DiagnosticsPanel({ measurementId, filename, mine }: { measurementId: string; filename: string; mine: boolean }) {
  const [naming, setNaming] = useState(false)
  // The dialog stays open while the lists get the new names.
  return (
    <>
      <Lists measurementId={measurementId} filename={filename} names={() => setNaming(true)} />
      <NamesDialog measurementId={measurementId} filename={filename} mine={mine} open={naming} onClose={() => setNaming(false)} />
    </>
  )
}

/** One probe goes to the request. But to the response when values were read: there the curves have what the response says. */
function showExchange(r: Exchange) {
  showRange(r)
  const { probeCount, setProbe } = useWorkspace.getState()
  if (probeCount === 1 && r.sid === 0x22 && r.state === 'positive') setProbe('p1', r.end_ns)
}

function showInTrace(r: Exchange) {
  showExchange(r)
  useLayout.setState({ bottom: 'trace', tracing: { messages: r.messages, t_ns: r.start_ns } })
}

function Lists({ measurementId, filename, names }: { measurementId: string; filename: string; names: () => void }) {
  const client = useQueryClient()
  const state = useDiagnostics()
  const { view, links, ecu, service } = state
  const [picked, setPicked] = useState<number | null>(null)
  const [choosing, setChoosing] = useState(false)
  const [menu, setMenu] = useState<{ x: number; y: number } | null>(null)
  const closeMenu = useCallback(() => setMenu(null), [])
  const queryKey = ['diagnostics', measurementId, links]
  const query = useQuery({
    queryKey,
    queryFn: () => api.diagnostics(measurementId, links),
    staleTime: Infinity,
    refetchInterval: (q) => (q.state.data?.status === 'pending' ? 500 : false),
  })
  const used = useQuery({ queryKey: ['names', measurementId], queryFn: () => api.usedNames(measurementId) })
  const data = query.data
  const all = useMemo(() => (data?.status === 'ready' ? exchangesOf(data) : []), [data])
  const choices = useMemo(() => choicesOf(all), [all])
  const rows = useMemo(() => chosenExchanges(all, state), [all, state])
  const counts = useMemo(() => resultCounts(all, state), [all, state])
  const allDtcs = useMemo(() => (data?.status === 'ready' ? dtcRows(data) : []), [data])
  const dtcs = useMemo(() => chosenDtcs(allDtcs, state), [allDtcs, state])
  useEffect(() => setPicked(null), [data])
  // A display can be from a recording with other ECUs.
  const ready = data?.status === 'ready'
  useEffect(() => {
    if (!ready) return
    if (ecu && !choices.ecus.some((x) => x.key === ecu)) useDiagnostics.setState({ ecu: null })
    if (service !== null && !choices.services.some((x) => x.sid === service)) useDiagnostics.setState({ service: null })
  }, [ready, choices, ecu, service])

  if (query.error) {
    return (
      <Notice tone="error">{query.error.message}
        {links && <> <button type="button" className="link" onClick={() => useDiagnostics.setState({ links: '' })}>Find the identifiers automatically</button></>}
      </Notice>
    )
  }
  if (data?.status === 'failed') {
    return (
      <Notice tone="error">The diagnostics could not be read: {data.error}{' '}
        <button type="button" className="link" onClick={async () => client.setQueryData(queryKey, await api.diagnostics(measurementId, links, true))}>Try again</button>
      </Notice>
    )
  }
  if (data?.status !== 'ready') return <p className="empty"><Spinner label="Looking for diagnostics" /></p>

  const codes = view === 'dtcs'
  const shown = codes ? dtcs.length : rows.length
  const save = () => download(new Blob([csvText(codes ? dtcsTable(dtcs, data.status_bits) : diagnosticsTable(rows, data.ids))], { type: 'text/csv' }), `${filename.replace(/\.[^.]*$/, '')}_${codes ? 'dtcs' : 'diagnostics'}.csv`)
  /** One message of the history of a DTC. No filter may hide it. */
  function open(row: number) {
    useDiagnostics.setState({ view: 'messages', search: '', service: null, ecu: null, result: null })
    setPicked(row)
    showExchange(all[row]!)
  }
  const current = picked !== null && rows.some((r) => r.row === picked) ? all[picked]! : null
  return (
    <div className="bus">
      <div className="trace-tools diagnostic-tools">
        <div className="segmented" role="group" aria-label="View">
          {Object.entries(VIEWS).map(([key, label]) => (
            <button key={key} type="button" aria-pressed={view === key} onClick={() => useDiagnostics.setState({ view: key as DiagnosticView })}>{label}{key === 'dtcs' && ` (${formatCount(allDtcs.length)})`}</button>
          ))}
        </div>
        <label className="search">
          <Icon name="search" />
          <input type="search" placeholder={codes ? 'DTC or ID' : 'DTC, DID, ID'} aria-label={codes ? 'Filter by DTC or identifier' : 'Filter by DTC, identifier or service'} value={state.search} onChange={(e) => useDiagnostics.setState({ search: e.target.value })} />
        </label>
        {choices.ecus.length > 1 && (
          <select className="ecus" aria-label="ECU" value={ecu ?? ''} onChange={(e) => useDiagnostics.setState({ ecu: e.target.value || null })}>
            <option value="">All ECUs</option>
            {choices.ecus.map((x) => <option key={x.key} value={x.key}>{x.name}</option>)}
          </select>
        )}
        {codes ? (
          <select aria-label="Kind of DTC" value={state.dtcs ?? ''} onChange={(e) => useDiagnostics.setState({ dtcs: (e.target.value || null) as DtcFilter | null })}>
            <option value="">All DTCs</option>
            {Object.entries(DTCS).map(([key, label]) => <option key={key} value={key}>{label}</option>)}
          </select>
        ) : (
          <>
            <select className="services" aria-label="Service" value={service ?? ''} onChange={(e) => useDiagnostics.setState({ service: e.target.value ? Number(e.target.value) : null })}>
              <option value="">All services</option>
              {choices.services.map((x) => <option key={x.sid} value={x.sid}>{x.name}</option>)}
            </select>
            <div className="segmented results" role="group" aria-label="Result">
              <button type="button" aria-pressed={!state.result} title={`${formatCount(all.length)} in the whole recording`} onClick={() => useDiagnostics.setState({ result: null })}>All <b>{formatCount(counts.all)}</b></button>
              {(Object.keys(RESULTS) as DiagnosticResult[]).map((key) => (
                <button key={key} type="button" className={counts[key] ? `has-${key}` : ''} aria-pressed={state.result === key} disabled={!counts[key] && state.result !== key} title={ABOUT_RESULTS[key]}
                  onClick={() => useDiagnostics.setState({ result: state.result === key ? null : key })}>{RESULTS[key]} <b>{formatCount(counts[key])}</b></button>
              ))}
            </div>
            <label className="inline" title="Testers send this service all the time, so that the ECU stays in its session"><input type="checkbox" checked={state.present} onChange={(e) => useDiagnostics.setState({ present: e.target.checked })} /> Tester present</label>
          </>
        )}
        <div className="tools-end">
          {codes && <span className="muted small" role="status">{formatCount(shown)} of {formatCount(allDtcs.length)} DTCs</span>}
          <button type="button" title="Which CAN identifiers are used for diagnostics" onClick={() => setChoosing(true)}>Identifiers{links && ' (own)'}</button>
          <button type="button" title="Names and units of DIDs and DTCs, from a description of the ECUs or a CSV file" onClick={names}>Names{!!used.data?.length && ` (${used.data.length})`}</button>
          {!codes && (
            <IconButton icon="columns" label="Choose columns" title="Choose columns. A right-click on the header does the same" aria-haspopup="menu"
              onClick={(e) => { const box = e.currentTarget.getBoundingClientRect(); setMenu({ x: box.left, y: box.bottom + 2 }) }} />
          )}
          <IconButton icon="download" label="Save this list as a CSV file" disabled={!shown} onClick={save} />
        </div>
      </div>
      {menu && <ColumnsMenu key={`${menu.x}/${menu.y}`} of={exchangeColumns} at={menu} onClose={closeMenu} onUsual={() => resetWidths('messages')} />}
      <IdentifiersDialog open={choosing} onClose={() => setChoosing(false)} data={data} own={!!links} />
      {data.until_ns !== null && <Notice tone="warning">This recording has very many diagnostic messages. The list ends at {formatSeconds(data.until_ns, 3)} s.</Notice>}
      {data.encrypted && <Notice tone="warning">Some diagnostics over Ethernet are encrypted (DoIP with TLS). They cannot be read.</Notice>}
      {!all.length ? <p className="empty">No diagnostic messages (UDS on CAN or DoIP) were found. If you know which CAN identifiers they have, enter them in “Identifiers”.</p>
        : codes ? <DtcList measurementId={measurementId} data={data} all={allDtcs} rows={dtcs} exchanges={all} open={open} />
        : !rows.length ? <p className="empty">No diagnostic message matches this filter.</p>
          : (
            <div className={`diagnostics ${current ? 'with-details' : ''}`}>
              <Exchanges rows={rows} picked={picked} pick={setPicked} onHeadMenu={(e) => { e.preventDefault(); setMenu({ x: e.clientX, y: e.clientY }) }} />
              {current && <ExchangeDetails key={current.row} measurementId={measurementId} links={links} of={current} close={() => setPicked(null)} />}
            </div>
          )}
    </div>
  )
}

const columnsFor = (width: string, packed: boolean): Record<ExchangeColumn, Column> => ({
  trace: { title: 'Trace', width: '30px', hint: 'Only the frames of this ECU and the tester in the trace, at this time. On Ethernet: all frames of DoIP' },
  start: { title: 'Start (s)', width: '64px', right: true },
  channel: { title: 'Ch', width: packed ? '24px' : '16px', right: true },
  ids: { title: 'Request → response', width, hint: 'CAN identifiers of the request and of the ECU that answers. On Ethernet, the addresses of the tester and the ECU' },
  service: { title: 'Service', width: 'minmax(110px, 1.1fr)' },
  request: { title: 'Request', width: 'minmax(100px, 1.3fr)' },
  'request-data': { title: 'Request data', width: 'minmax(116px, 0.7fr)', hint: 'The bytes of the request, without those of the transport protocol. At most the first 64' },
  'request-length': { title: 'Req. len', width: '56px', right: true, hint: 'Number of bytes of the request' },
  response: { title: 'Response', width: 'minmax(120px, 2fr)' },
  'response-data': { title: 'Response data', width: 'minmax(180px, 1.3fr)', hint: 'The bytes of the response, without those of the transport protocol. At most the first 64' },
  'response-length': { title: 'Resp. len', width: '62px', right: true, hint: 'Number of bytes of the response' },
  after: { title: 'After', width: '72px', right: true, hint: 'From the end of the request to the beginning of the final response. +1: the ECU has asked for more time once (NRC 0x78)' },
})

const groupOf = (key: ExchangeColumn) => (key.startsWith('request') ? 'request' : key.startsWith('response') ? 'response' : key === 'after' ? 'after' : '')

const SORTED_BY: Record<ExchangeColumn, ((r: Exchange) => number | string | null) | null> = {
  trace: null, start: null, channel: null, ids: (r) => r.ids, service: (r) => r.sid, request: (r) => r.asked || null, 'request-data': (r) => r.asked_data, 'request-length': (r) => r.asked_length,
  response: (r) => resultText(r), 'response-data': (r) => r.answered_data, 'response-length': (r) => r.answered_length, after: (r) => r.after_ns,
}

const startText = (r: Exchange) => formatSeconds(Math.round(r.start_ns / 1e6) * 1e6, 3)
const isWrong = (r: Exchange) => r.state === 'negative' || r.state === 'pending' || r.state === 'refused'
const afterText = (r: Exchange) => (r.after_ns === null ? '–' : `${formatLength(r.after_ns)}${r.pending ? ` +${r.pending}` : ''}`)

function cellOf(r: Exchange, key: ExchangeColumn): ReactNode {
  switch (key) {
    case 'trace': return '' // it has a button
    case 'start': return startText(r)
    case 'channel': return <span title={channelName(r.channel)}>{channelShort(r.channel)}</span>
    case 'ids': return <span title={r.ids}>{r.ids}</span>
    case 'service': return <span title={r.service}><b>{sidText(r.sid)}</b> {r.service}</span>
    case 'request': return <span title={r.asked}>{r.request_id === null ? <span className="muted">not recorded</span> : r.asked}</span>
    case 'request-data': return <Bytes text={bytesText(r.asked_data, r.asked_length)} />
    case 'request-length': return r.asked_length ?? '–'
    case 'response': {
      const result = resultText(r)
      return (
        <span title={[result, r.problem].filter(Boolean).join('\n')} className={isWrong(r) ? 'error-text' : r.state === 'none' || r.state === 'silent' ? 'muted' : ''}>
          {r.problem ? <span className="mark warning-mark" role="img" aria-label="Damaged"><Icon name="warning" size={13} /></span> : isWrong(r) && <span className="mark"><Icon name="close" size={12} /></span>}
          {r.problem && !r.answered && r.state !== 'none' ? r.problem : result}
        </span>
      )
    }
    case 'response-data': return <Bytes text={bytesText(r.answered_data, r.answered_length)} />
    case 'response-length': return r.answered_length ?? '–'
    case 'after': return afterText(r)
  }
}
const Bytes = ({ text }: { text: string }) => (text ? <span className="bytes" title={text}>{text}</span> : '–')

function Exchanges({ rows: chosen, picked, pick, onHeadMenu }: { rows: Exchange[]; picked: number | null; pick: (row: number) => void; onHeadMenu: (e: MouseEvent) => void }) {
  const keys = exchangeColumns.use((s) => s.shown)
  const { rows, sorting } = useSorted(chosen, keys.map((key) => SORTED_BY[key]), keys)
  const usual = useMemo(() => {
    const packed = chosen.some((r) => busOf(r.channel) === DOIP)
    const longest = chosen.reduce((most, r) => Math.max(most, r.ids.length), 0)
    const all = columnsFor(`${Math.min(Math.max(longest * 6.2 + 8, 108), 172)}px`, packed)
    // A line before the request, before the response, and before what comes after them
    return keys.map((key, i) => ({ ...all[key], begins: i > 0 && groupOf(key) !== groupOf(keys[i - 1]!) }))
  }, [chosen, keys])
  const { columns, resizing } = useResized('messages', keys, usual)
  const at = picked === null ? -1 : rows.findIndex((r) => r.row === picked)
  function show(i: number) {
    pick(rows[i]!.row)
    showExchange(rows[i]!)
  }
  return (
    <RowList label="Diagnostic messages" columns={columns} wide resizing={resizing} onHeadMenu={onHeadMenu} sorting={sorting} count={rows.length} selected={at < 0 ? null : at} pick={show}
      action={(i) => (
        <IconButton icon="frames" label={`Show ${rows[i]!.service} in the trace`} onClick={() => { pick(rows[i]!.row); showInTrace(rows[i]!) }} />
      )}
      cells={(i) => keys.map((key) => cellOf(rows[i]!, key))} />
  )
}

/** Both messages of a row, byte by byte. */
function ExchangeDetails({ measurementId, links, of, close }: { measurementId: string; links: string; of: Exchange; close: () => void }) {
  const found = useQuery({ queryKey: ['diagnostic', measurementId, links, of.row], staleTime: Infinity, queryFn: () => api.diagnostic(measurementId, links, of.row) })
  const about = [`${startText(of)} s`, channelName(of.channel), of.ids, of.after_ns !== null && `answered after ${formatLength(of.after_ns)}`].filter(Boolean).join(' · ')
  return (
    <Details label="Request and response" title={`${sidText(of.sid)} ${of.service}`} about={about} trace={() => showInTrace(of)} close={close}>
      {found.error ? <Notice tone="error">{found.error.message}</Notice> : !found.data ? <p className="empty"><Spinner label="Loading" /></p> : (
        <>
          <Curves measurementId={measurementId} of={of} />
          {found.data.request && <Message title="Request" from={of.sides[0]} message={found.data.request} />}
          {found.data.response ? <Message title="Response" from={of.sides[1]} message={found.data.response} /> : <p className={isWrong(of) ? 'error-text' : 'muted'}>{resultText(of)}</p>}
          {of.pending > 0 && <p className="muted small">Before that, the ECU has asked for more time {of.pending === 1 ? 'once' : `${of.pending} times`} (NRC 0x78).</p>}
          {found.data.sources.length > 0 && <p className="muted small">Names from {sourcesText(found.data.sources)}</p>}
        </>
      )}
    </Details>
  )
}

/** The numbers of a response, as they were at all other times too. */
function Curves({ measurementId, of }: { measurementId: string; of: Exchange }) {
  const { data: groups } = useQuery({ queryKey: ['channels', measurementId], queryFn: () => api.channels(measurementId), staleTime: Infinity })
  const plotted = useWorkspace((s) => s.signals)
  const found = useMemo(() => curvesOf(of, groups ?? []), [of, groups])
  if (!found.length) return null
  return (
    <p className="diagnostic-curves">
      {found.map((group) => {
        const name = group.name.slice(7)
        const missing = group.signals.filter((s) => !plotted[s.id]).map((signal) => ({ signal, group }))
        const full = missing.length > MOST_SIGNALS - Object.keys(plotted).length
        return (
          <button key={group.id} type="button" disabled={!missing.length || full} title={full ? `The graph can show ${MOST_SIGNALS} signals.` : `All values that were read from this ECU: ${formatCount(group.sample_count)}`}
            onClick={() => useWorkspace.getState().addMany(missing)}><Icon name="plus" /> {missing.length ? `Draw ${name}` : `${name} is drawn`}</button>
        )
      })}
    </p>
  )
}

function IdentifiersDialog({ open, onClose, data, own }: { open: boolean; onClose: () => void; data: Diagnostics; own: boolean }) {
  return (
    <Dialog title="Identifiers of the diagnostics" open={open} onClose={onClose} className="identifiers-dialog">
      {open && <Identifiers data={data} own={own} done={onClose} />}
    </Dialog>
  )
}

const EMPTY: Pair = { channel: '1', request: '', response: '' }

function Identifiers({ data, own, done }: { data: Diagnostics; own: boolean; done: () => void }) {
  const known = useMemo(() => pairsOf(data), [data])
  const [pairs, setPairs] = useState<Pair[]>(known.length ? known : [EMPTY])
  const [error, setError] = useState('')
  const set = (i: number, patch: Partial<Pair>) => { setError(''); setPairs(pairs.map((p, n) => (n === i ? { ...p, ...patch } : p))) }
  const use = (links: string) => { useDiagnostics.setState({ links, ecu: null, service: null }); done() }
  function submit(e: FormEvent) {
    e.preventDefault()
    const result = linksOf(pairs)
    if ('error' in result) setError(result.error)
    else use(result.links)
  }
  return (
    <form onSubmit={submit}>
      <p>{own ? 'These are your own identifiers. Change them if an ECU is missing or wrong.' : known.length ? 'These identifiers were found by what their frames contain. Change them if an ECU is missing or wrong.' : 'No identifiers were found on CAN. Enter them if an ECU is missing.'} An identifier for requests to all ECUs, such as 0x7DF, has a line for each ECU that answers.</p>
      {data.ids.some((x) => busOf(x.channel) === DOIP) && <p>The ECUs on Ethernet (DoIP) are not in this list. Their messages say from whom they are.</p>}
      <table className="identifiers">
        <thead><tr><th>CAN channel</th><th>Request ID</th><th>Response ID</th><th /></tr></thead>
        <tbody>
          {pairs.map((p, i) => (
            <tr key={i}>
              <td><input type="number" min={1} max={999} required aria-label={`CAN channel of line ${i + 1}`} value={p.channel} onChange={(e) => set(i, { channel: e.target.value })} /></td>
              <td><input spellCheck={false} placeholder="7E0" aria-label={`Request ID of line ${i + 1}`} value={p.request} onChange={(e) => set(i, { request: e.target.value })} /></td>
              <td><input spellCheck={false} placeholder="7E8" aria-label={`Response ID of line ${i + 1}`} value={p.response} onChange={(e) => set(i, { response: e.target.value })} /></td>
              <td><IconButton icon="close" label={`Remove line ${i + 1}`} onClick={() => setPairs(pairs.filter((_, n) => n !== i))} /></td>
            </tr>
          ))}
        </tbody>
      </table>
      <div><button type="button" onClick={() => setPairs([...pairs, { ...EMPTY, channel: pairs.at(-1)?.channel ?? '1' }])}><Icon name="plus" /> Add ECU</button></div>
      <footer>
        <span className="error-text" role="alert">{error}</span>
        {own && <button type="button" onClick={() => use('')}>Find automatically</button>}
        <button type="submit" className="primary">Use these identifiers</button>
      </footer>
    </form>
  )
}
