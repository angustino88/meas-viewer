import { useQuery, useQueryClient } from '@tanstack/react-query'
import { type FormEvent, useEffect, useMemo, useState } from 'react'
import { api } from '../../api/client'
import type { Diagnostics } from '../../api/types'
import { busOf, channelName, channelShort, DOIP } from '../../shared/buses'
import { download } from '../../shared/download'
import { formatCount, formatLength, formatSeconds } from '../../shared/format'
import { Dialog, Icon, IconButton, Notice, Spinner } from '../../shared/ui'
import { csvText } from './busTable'
import { NamesDialog } from './NamesDialog'
import { Message } from './DiagnosticBytes'
import { choicesOf, chosenDtcs, chosenExchanges, type DiagnosticResult, diagnosticsTable, type DiagnosticView, DTCS, type DtcFilter, dtcRows, dtcsTable, type Exchange, exchangesOf, linksOf, type Pair, pairsOf, RESULTS, resultText, sidText, sourcesText, useDiagnostics, VIEWS } from './diagnostics'
import { curvesOf } from './didSignals'
import { DtcList } from './DtcList'
import { showRange } from './events'
import { type Column, RowList } from './RowList'
import { useSorted } from './sorting'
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

function Lists({ measurementId, filename, names }: { measurementId: string; filename: string; names: () => void }) {
  const client = useQueryClient()
  const state = useDiagnostics()
  const { view, links, ecu, service } = state
  const [picked, setPicked] = useState<number | null>(null)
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
  const [shown, total] = codes ? [dtcs.length, allDtcs.length] : [rows.length, all.length]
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
      <div className="trace-tools">
        <div className="segmented" role="group" aria-label="View">
          {Object.entries(VIEWS).map(([key, label]) => (
            <button key={key} type="button" aria-pressed={view === key} onClick={() => useDiagnostics.setState({ view: key as DiagnosticView })}>{label}{key === 'dtcs' && ` (${formatCount(allDtcs.length)})`}</button>
          ))}
        </div>
        <label className="search">
          <Icon name="search" />
          <input type="search" placeholder={codes ? 'DTC or ID' : 'DTC, DID, service or ID'} aria-label={codes ? 'Filter by DTC or identifier' : 'Filter by DTC, identifier or service'} value={state.search} onChange={(e) => useDiagnostics.setState({ search: e.target.value })} />
        </label>
        {choices.ecus.length > 1 && (
          <select aria-label="ECU" value={ecu ?? ''} onChange={(e) => useDiagnostics.setState({ ecu: e.target.value || null })}>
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
            <select aria-label="Result" value={state.result ?? ''} onChange={(e) => useDiagnostics.setState({ result: (e.target.value || null) as DiagnosticResult | null })}>
              <option value="">All results</option>
              {Object.entries(RESULTS).map(([key, label]) => <option key={key} value={key}>{label}</option>)}
            </select>
            <label className="inline" title="Testers send this service all the time, so that the ECU stays in its session"><input type="checkbox" checked={state.present} onChange={(e) => useDiagnostics.setState({ present: e.target.checked })} /> Tester present</label>
          </>
        )}
        <button type="button" title="Which CAN identifiers are used for diagnostics" onClick={() => setChoosing(true)}>Identifiers{links && ' (own)'}</button>
        <button type="button" title="Names and units of DIDs and DTCs, from a description of the ECUs or a CSV file" onClick={names}>Names{!!used.data?.length && ` (${used.data.length})`}</button>
        <IconButton icon="download" label="Save this list as a CSV file" disabled={!shown} onClick={save} />
        <span className="muted small" role="status">{formatCount(shown)} of {formatCount(total)} {codes ? 'DTCs' : 'rows'}</span>
      </div>
      <IdentifiersDialog open={choosing} onClose={() => setChoosing(false)} data={data} own={!!links} />
      {data.until_ns !== null && <Notice tone="warning">This recording has very many diagnostic messages. The list ends at {formatSeconds(data.until_ns, 3)} s.</Notice>}
      {data.encrypted && <Notice tone="warning">Some diagnostics over Ethernet are encrypted (DoIP with TLS). They cannot be read.</Notice>}
      {!all.length ? <p className="empty">No diagnostic messages (UDS on CAN or DoIP) were found. If you know which CAN identifiers they have, enter them in “Identifiers”.</p>
        : codes ? <DtcList measurementId={measurementId} data={data} all={allDtcs} rows={dtcs} exchanges={all} open={open} />
        : !rows.length ? <p className="empty">No diagnostic message matches this filter.</p>
          : (
            <div className="diagnostics">
              <Exchanges rows={rows} picked={picked} pick={setPicked} />
              <Details measurementId={measurementId} links={links} of={current} data={data} />
            </div>
          )}
    </div>
  )
}

const columnsFor = (width: string, packed: boolean): Column[] => [
  { title: 'Show', width: '40px', hint: 'Only the frames of this ECU and the tester in the trace, at this time. On Ethernet: all frames of DoIP' },
  { title: 'Start (s)', width: '64px', right: true },
  { title: 'Ch', width: packed ? '24px' : '16px', right: true },
  { title: 'Request → response', width, hint: 'CAN identifiers of the request and of the ECU that answers. On Ethernet, the addresses of the tester and the ECU' },
  { title: 'Service', width: 'minmax(90px, 1fr)' },
  { title: 'Request', width: 'minmax(100px, 1.3fr)' },
  { title: 'Response', width: 'minmax(120px, 1.7fr)' },
  { title: 'After', width: '72px', right: true, hint: 'From the end of the request to the beginning of the final response. +1: the ECU has asked for more time once (NRC 0x78)' },
]

function Exchanges({ rows: chosen, picked, pick }: { rows: Exchange[]; picked: number | null; pick: (row: number) => void }) {
  const { rows, sorting } = useSorted(chosen, [null, null, null, (r) => r.ids, (r) => r.sid, (r) => r.asked || null, (r) => resultText(r), (r) => r.after_ns])
  const columns = useMemo(() => {
    const packed = chosen.some((r) => busOf(r.channel) === DOIP)
    return columnsFor(chosen.some((r) => r.ecu.extended) ? '172px' : packed ? '126px' : '108px', packed)
  }, [chosen])
  const at = picked === null ? -1 : rows.findIndex((r) => r.row === picked)
  function show(i: number) {
    pick(rows[i]!.row)
    showExchange(rows[i]!)
  }
  return (
    <RowList label="Diagnostic messages" columns={columns} sorting={sorting} count={rows.length} selected={at < 0 ? null : at} pick={show}
      action={(i) => (
        <button type="button" className="link" aria-label={`Show ${rows[i]!.service} in the trace`} onClick={() => {
          show(i)
          useLayout.setState({ bottom: 'trace', tracing: { messages: rows[i]!.messages, t_ns: rows[i]!.start_ns } })
        }}>Trace</button>
      )}
      cells={(i) => {
        const r = rows[i]!
        const result = resultText(r)
        const wrong = r.state === 'negative' || r.state === 'pending' || r.state === 'refused'
        return [
          '', formatSeconds(Math.round(r.start_ns / 1e6) * 1e6, 3), <span title={channelName(r.channel)}>{channelShort(r.channel)}</span>, <span title={r.ids}>{r.ids}</span>,
          <span title={r.service}><b>{sidText(r.sid)}</b> {r.service}</span>, <span title={r.asked}>{r.request_id === null ? <span className="muted">not recorded</span> : r.asked}</span>,
          <span title={[result, r.problem].filter(Boolean).join('\n')} className={wrong ? 'error-text' : r.state === 'none' || r.state === 'silent' ? 'muted' : ''}>
            {r.problem && <span className="error-text" aria-label="Damaged or unusual"><Icon name="warning" size={13} /></span>} {r.problem && !r.answered && r.state !== 'none' ? r.problem : result}
          </span>,
          r.after_ns === null ? '–' : `${formatLength(r.after_ns)}${r.pending ? ` +${r.pending}` : ''}`,
        ]
      }} />
  )
}

/** Both messages of a row, byte by byte. */
function Details({ measurementId, links, of, data }: { measurementId: string; links: string; of: Exchange | null; data: Diagnostics }) {
  const found = useQuery({
    queryKey: ['diagnostic', measurementId, links, of?.row], enabled: !!of, staleTime: Infinity,
    queryFn: () => api.diagnostic(measurementId, links, of!.row),
  })
  if (!of) return <aside className="diagnostic"><p className="empty">Click a row to see its bytes.</p></aside>
  if (found.error) return <aside className="diagnostic"><Notice tone="error">{found.error.message}</Notice></aside>
  if (!found.data) return <aside className="diagnostic"><p className="empty"><Spinner label="Loading" /></p></aside>
  const { request, response, sources } = found.data
  return (
    <aside className="diagnostic" aria-label="Request and response" key={of.row}>
      <Curves measurementId={measurementId} of={of} />
      {request && <Message title="Request" from={of.sides[0]} message={request} />}
      {response ? <Message title="Response" from={of.sides[1]} message={response} /> : <p className="muted">{resultText(of)}</p>}
      {data.links.length > 0 && of.pending > 0 && <p className="muted small">Before that, the ECU has asked for more time {of.pending === 1 ? 'once' : `${of.pending} times`} (NRC 0x78).</p>}
      {sources.length > 0 && <p className="muted small">Names from {sourcesText(sources)}</p>}
    </aside>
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
