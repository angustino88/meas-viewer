import { useQuery, useQueryClient } from '@tanstack/react-query'
import { type FormEvent, type ReactNode, useEffect, useMemo, useState } from 'react'
import { api } from '../../api/client'
import type { Diagnostics } from '../../api/types'
import { busOf, channelName, channelShort, DOIP } from '../../shared/buses'
import { download } from '../../shared/download'
import { formatCount, formatLength, formatSeconds } from '../../shared/format'
import { Dialog, Empty, Icon, IconButton, Notice, Spinner } from '../../shared/ui'
import { csvText } from './busTable'
import { ChosenList, ColumnsButton } from './ChosenList'
import { Counts, CountsLine } from './Counts'
import { NamesDialog } from './NamesDialog'
import { Details, Message, WithDetails } from './DiagnosticBytes'
import { ABOUT_RESULTS, bytesText, choicesOf, chosenDtcs, chosenExchanges, dtcCounts, type DiagnosticResult, diagnosticsTable, DTC_LIST, type DiagnosticView, DTCS, type DtcFilter, dtcRows, dtcsTable, type Exchange, type ExchangeColumn, exchangesOf, linksOf, MESSAGE_LIST, type Pair, pairsOf, resultCounts, RESULTS, resultText, sidText, sourcesText, useDiagnostics, VIEWS } from './diagnostics'
import { curvesOf } from './didSignals'
import { DtcList } from './DtcList'
import { showRange } from './events'
import { useSortedBy } from './listTable'
import { followInTrace, showInTrace, wantsWindow } from '../trace/window'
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

function traceExchange(r: Exchange, inWindow: boolean) {
  showExchange(r)
  showInTrace(r.messages, r.start_ns, inWindow)
}

function Lists({ measurementId, filename, names }: { measurementId: string; filename: string; names: () => void }) {
  const client = useQueryClient()
  const state = useDiagnostics()
  const { view, links, ecu, service } = state
  const [picked, setPicked] = useState<number | null>(null)
  const [pickedDtc, setPickedDtc] = useState<number | null>(null)
  const [choosing, setChoosing] = useState(false)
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
  const dtcCount = useMemo(() => dtcCounts(allDtcs, state), [allDtcs, state])
  useEffect(() => { setPicked(null); setPickedDtc(null) }, [data])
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
  if (data?.status !== 'ready') return <p className="empty"><Spinner label="Searching for diagnostics" /></p>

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
        {!codes && (
          <select className="services" aria-label="Service" value={service ?? ''} onChange={(e) => useDiagnostics.setState({ service: e.target.value ? Number(e.target.value) : null })}>
            <option value="">All services</option>
            {choices.services.map((x) => <option key={x.sid} value={x.sid}>{x.name}</option>)}
          </select>
        )}
        <div className="tools-end">
          <button type="button" title="Which CAN identifiers are used for diagnostics" onClick={() => setChoosing(true)}>Identifiers{links && ' (own)'}</button>
          <button type="button" title="Names and units of DIDs and DTCs, from a description of the ECUs or a CSV file" onClick={names}>Names{!!used.data?.length && ` (${used.data.length})`}</button>
          {codes ? <ColumnsButton of={DTC_LIST} /> : <ColumnsButton of={MESSAGE_LIST} />}
          <IconButton icon="download" label="Save this list as a CSV file" disabled={!shown} onClick={save} />
        </div>
      </div>
      {(codes ? allDtcs : all).length > 0 && (
        <CountsLine>
          {codes ? (
            <Counts label="Kind of DTC" all={dtcCount.all} value={state.dtcs} set={(dtcs) => useDiagnostics.setState({ dtcs })}
              of={(Object.keys(DTCS) as DtcFilter[]).map((key) => ({ key, label: DTCS[key], count: dtcCount[key], tone: key === 'back' || key === 'failed' ? 'critical' : undefined }))} />
          ) : (
            <>
              <Counts label="Result" all={counts.all} about={`${formatCount(all.length)} in the whole recording`} value={state.result} set={(result) => useDiagnostics.setState({ result })}
                of={(Object.keys(RESULTS) as DiagnosticResult[]).map((key) => ({ key, label: RESULTS[key], count: counts[key], about: ABOUT_RESULTS[key], tone: key === 'problem' ? 'warning' : 'critical' }))} />
              <label className="inline" title="Testers send this service all the time, so that the ECU stays in its session"><input type="checkbox" checked={state.present} onChange={(e) => useDiagnostics.setState({ present: e.target.checked })} /> Tester present</label>
            </>
          )}
        </CountsLine>
      )}
      {links && (
        <p className="own-identifiers small">
          <Icon name="warning" /> <span>Only the CAN identifiers that were entered by hand are read. Other ECUs are not shown.</span>
          <button type="button" className="link" onClick={() => useDiagnostics.setState({ links: '', ecu: null, service: null })}>Find automatically</button>
        </p>
      )}
      <IdentifiersDialog open={choosing} onClose={() => setChoosing(false)} data={data} own={!!links} />
      {data.until_ns !== null && <Notice tone="warning">This recording has very many diagnostic messages. The list ends at {formatSeconds(data.until_ns, 3)} s.</Notice>}
      {data.encrypted && <Notice tone="warning">Some diagnostics over Ethernet are encrypted (DoIP with TLS). They cannot be read.</Notice>}
      {!all.length ? <Empty icon="plug" action={<button type="button" onClick={() => setChoosing(true)}>Enter the identifiers</button>}>No diagnostic messages (UDS on CAN or DoIP) were found. If you know their CAN identifiers, enter them.</Empty>
        : codes ? <DtcList measurementId={measurementId} data={data} all={allDtcs} rows={dtcs} exchanges={all} picked={pickedDtc} pick={setPickedDtc} open={open} />
        : !rows.length ? <Empty icon="search">No diagnostic message matches this filter.</Empty>
          : (
            <WithDetails open={!!current}>
              <Exchanges rows={rows} picked={picked} pick={setPicked} />
              {current && <ExchangeDetails key={current.row} measurementId={measurementId} links={links} of={current} close={() => setPicked(null)} />}
            </WithDetails>
          )}
    </div>
  )
}

const SORTED_BY: Partial<Record<ExchangeColumn, (r: Exchange) => number | string | null>> = {
  ids: (r) => r.ids, service: (r) => r.sid, request: (r) => r.asked || null, 'request-data': (r) => r.asked_data, 'request-length': (r) => r.asked_length,
  response: (r) => resultText(r), 'response-data': (r) => r.answered_data, 'response-length': (r) => r.answered_length, after: (r) => r.after_ns,
}

const startText = (r: Exchange) => formatSeconds(Math.round(r.start_ns / 1e6) * 1e6, 3)
const isWrong = (r: Exchange) => r.state === 'negative' || r.state === 'pending' || r.state === 'refused'
const afterText = (r: Exchange) => (r.after_ns === null ? '–' : `${formatLength(r.after_ns)}${r.pending ? ` +${r.pending}` : ''}`)

function cellsOf(r: Exchange): Record<ExchangeColumn, ReactNode> {
  const result = resultText(r)
  return {
    trace: '', // it has a button
    start: startText(r),
    channel: <span title={channelName(r.channel)}>{channelShort(r.channel)}</span>,
    ids: <span title={r.ids}>{r.ids}</span>,
    service: <span title={r.service}><b>{sidText(r.sid)}</b> {r.service}</span>,
    request: <span title={r.asked}>{r.request_id === null ? <span className="muted">not recorded</span> : r.asked}</span>,
    'request-data': <Bytes text={bytesText(r.asked_data, r.asked_length)} />,
    'request-length': r.asked_length ?? '–',
    response: (
      <span title={[result, r.problem].filter(Boolean).join('\n')} className={isWrong(r) ? 'error-text' : r.state === 'none' || r.state === 'silent' ? 'muted' : ''}>
        {r.problem ? <span className="mark warning-mark" role="img" aria-label="Damaged"><Icon name="warning" size={13} /></span> : isWrong(r) && <span className="mark"><Icon name="close" size={12} /></span>}
        {r.problem && !r.answered && r.state !== 'none' ? r.problem : result}
      </span>
    ),
    'response-data': <Bytes text={bytesText(r.answered_data, r.answered_length)} />,
    'response-length': r.answered_length ?? '–',
    after: afterText(r),
  }
}
const Bytes = ({ text }: { text: string }) => (text ? <span className="bytes" title={text}>{text}</span> : '–')

function Exchanges({ rows: chosen, picked, pick }: { rows: Exchange[]; picked: number | null; pick: (row: number) => void }) {
  const { rows, sorting } = useSortedBy(MESSAGE_LIST, chosen, SORTED_BY)
  const fit = useMemo(() => {
    const longest = chosen.reduce((most, r) => Math.max(most, r.ids.length), 0)
    return { ids: `${Math.min(Math.max(longest * 6.2 + 8, 108), 172)}px`, ...(chosen.some((r) => busOf(r.channel) === DOIP) ? { channel: '24px' } : {}) }
  }, [chosen])
  const at = picked === null ? -1 : rows.findIndex((r) => r.row === picked)
  function show(i: number) {
    const r = rows[i]!
    pick(r.row)
    showExchange(r)
    followInTrace(r.messages, r.start_ns)
  }
  return (
    <ChosenList table={MESSAGE_LIST} fit={fit} label="Diagnostic messages" sorting={sorting} count={rows.length} selected={at < 0 ? null : at} pick={show}
      action={(i) => (
        <IconButton icon="frames" label={`Show ${rows[i]!.service} in the trace`} onClick={(e) => { pick(rows[i]!.row); traceExchange(rows[i]!, wantsWindow(e)) }} />
      )}
      cells={(i) => cellsOf(rows[i]!)} />
  )
}

/** Both messages of a row, byte by byte. */
function ExchangeDetails({ measurementId, links, of, close }: { measurementId: string; links: string; of: Exchange; close: () => void }) {
  const found = useQuery({ queryKey: ['diagnostic', measurementId, links, of.row], staleTime: Infinity, queryFn: () => api.diagnostic(measurementId, links, of.row) })
  const about = [`${startText(of)} s`, channelName(of.channel), of.ids, of.after_ns !== null && `answered after ${formatLength(of.after_ns)}`].filter(Boolean).join(' · ')
  return (
    <Details label="Request and response" title={`${sidText(of.sid)} ${of.service}`} about={about} trace={(inWindow) => traceExchange(of, inWindow)} close={close}>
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
      <p>{own ? 'These are your own identifiers. Change them if an ECU is missing or incorrect.' : known.length ? 'These identifiers were found by what their frames contain. Change them if an ECU is missing or incorrect.' : 'No identifiers were found on CAN. Enter them if an ECU is missing.'} An identifier for requests to all ECUs, such as 0x7DF, has a line for each ECU that answers.</p>
      {data.ids.some((x) => busOf(x.channel) === DOIP) && <p>The ECUs on Ethernet (DoIP) are not in this list. Their messages already contain the sender.</p>}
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
