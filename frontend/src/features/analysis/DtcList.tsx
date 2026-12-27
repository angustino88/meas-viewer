import { useQuery } from '@tanstack/react-query'
import { useMemo, useState } from 'react'
import { api } from '../../api/client'
import type { Diagnostics } from '../../api/types'
import { formatCount, formatSeconds } from '../../shared/format'
import { Notice, Spinner } from '../../shared/ui'
import { Details, Message } from './DiagnosticBytes'
import { type DtcRow, type Exchange, historyOf, lastText, shortStatus, statusText, sourcesText, useDiagnostics } from './diagnostics'
import { showRange } from './events'
import { type Column, RowList } from './RowList'
import { useSorted } from './sorting'
import { useResized } from './widths'
import { useLayout } from '../workspace/shortcuts'

const time = (ns: number) => formatSeconds(Math.round(ns / 1e6) * 1e6, 3)

const KEYS = ['ecu', 'dtc', 'first', 'last', 'changes', 'cleared', 'back']

/** The longest name of an ECU gets its place, up to a limit: "CAN 2, 0x18DAF110" fits. */
const columnsFor = (rows: DtcRow[]): Column[] => [
  { title: 'ECU', width: `${Math.min(Math.max(...rows.map((d) => d.ecuText.length)), 20) * 6 + 6}px`, hint: 'CAN identifier of the ECU that has the DTC. On Ethernet its address' },
  { title: 'DTC', width: rows.some((d) => d.name) ? 'minmax(100px, 2fr)' : '84px' },
  { title: 'First status', width: 'minmax(110px, 1.5fr)', hint: 'When the DTC was read for the first time' },
  { title: 'Last status', width: 'minmax(110px, 1.5fr)', hint: 'What the recording says at its end' },
  { title: 'Changes', width: '56px', right: true, hint: 'How often the status was another one than before' },
  { title: 'Cleared (s)', width: '76px', right: true, hint: 'The last time that the ECU has cleared the DTC' },
  { title: 'Back (s)', width: '64px', right: true, hint: 'When it had a fault again after that' },
]

/** Every trouble code of each ECU, and what has become of it. */
export function DtcList({ measurementId, data, all, rows: chosen, exchanges, open }: {
  measurementId: string; data: Diagnostics; all: DtcRow[]; rows: DtcRow[]; exchanges: Exchange[]; open: (row: number) => void
}) {
  const [picked, setPicked] = useState<number | null>(null)
  const names = data.status_bits
  const { columns, resizing } = useResized('dtcs', KEYS, useMemo(() => columnsFor(all), [all]))
  const { rows, sorting } = useSorted(chosen, [(d) => d.ecuText, (d) => d.text, (d) => d.first_status, (d) => (d.last.kind === 'read' ? d.last.status : null), (d) => d.changes, (d) => d.cleared_ns, (d) => d.back_ns])
  if (!all.length) return <p className="empty">No response with the status of a DTC was found (service 0x19).</p>
  if (!rows.length) return <p className="empty">No DTC matches this filter.</p>
  const at = rows.findIndex((d) => d.index === picked)
  return (
    <>
      {data.more_dtcs && <Notice tone="warning">This recording has very many DTCs. Only the first {formatCount(all.length)} are in the list.</Notice>}
      <div className={`diagnostics ${at < 0 ? '' : 'with-details'}`}>
        <RowList label="DTCs" columns={columns} wide resizing={resizing} sorting={sorting} count={rows.length} selected={at < 0 ? null : at} pick={(i) => setPicked(rows[i]!.index)}
          cells={(i) => {
            const d = rows[i]!
            return [
              <span title={d.ecuText}>{d.ecuText}</span>, <span title={`${d.text} ${d.name}`}><b>{d.text}</b> {d.name}</span>, <span title={statusText(d.first_status, names)}>{shortStatus(d.first_status, names)}</span>,
              <span title={lastText(d, names)} className={d.last.kind === 'read' ? '' : 'muted'}>{lastText(d, names, true)}</span>,
              d.changes || '–', d.cleared_ns === null ? '–' : time(d.cleared_ns), d.back_ns === null ? '–' : <span className="error-text">{time(d.back_ns)}</span>,
            ]
          }} />
        {at >= 0 && <History key={picked} measurementId={measurementId} of={rows[at]!} names={names} exchanges={exchanges} open={open} close={() => setPicked(null)} />}
      </div>
    </>
  )
}

function History({ measurementId, of, names, exchanges, open, close }: { measurementId: string; of: DtcRow; names: string[]; exchanges: Exchange[]; open: (row: number) => void; close: () => void }) {
  const history = useMemo(() => historyOf(of, names), [of, names])
  const trace = (row: number) => {
    showRange(exchanges[row]!)
    useLayout.setState({ bottom: 'trace', tracing: { messages: exchanges[row]!.messages, t_ns: exchanges[row]!.start_ns } })
  }
  return (
    <Details label="History of the DTC" title={`${of.text} ${of.name}`} about={`${of.ecuText} · 0x${of.number.toString(16).toUpperCase().padStart(6, '0')}`} close={close}>
      <ol className="dtc-history">
        {history.map((e, i) => (
          <li key={i} className={e.kind}>
            <div><b>{time(e.at_ns)} s</b> <button type="button" className="link" onClick={() => open(e.row)}>Message</button> <button type="button" className="link" onClick={() => trace(e.row)}>Trace</button></div>
            {e.text}
            {i === 0 && of.left_out > 0 && <p className="muted small">{formatCount(of.left_out)} entries after this one are not kept.</p>}
          </li>
        ))}
      </ol>
      {of.unasked > 0 && <p className="muted small">After that, {of.unasked === 1 ? 'a list' : `${formatCount(of.unasked)} lists`} came without this DTC, but the tester had asked for other status bits. So nothing is known about it from then on.</p>}
      {of.records.length > 0 && (
        <>
          <h4>Snapshots and extended data</h4>
          {of.records.map((row) => <Record key={row} measurementId={measurementId} of={exchanges[row]!} />)}
        </>
      )}
    </Details>
  )
}

/** Its bytes are loaded when it is opened. */
function Record({ measurementId, of }: { measurementId: string; of: Exchange }) {
  const [opened, setOpened] = useState(false)
  const links = useDiagnostics((s) => s.links)
  const found = useQuery({ queryKey: ['diagnostic', measurementId, links, of.row], enabled: opened, staleTime: Infinity, queryFn: () => api.diagnostic(measurementId, links, of.row) })
  return (
    <details className="dtc-record" onToggle={(e) => setOpened(e.currentTarget.open)}>
      <summary>{time(of.start_ns)} s: {of.answered}</summary>
      {found.error ? <Notice tone="error">{found.error.message}</Notice>
        : found.data?.response ? (
          <>
            <Message title="Response" from={of.ids.split(' → ')[1]!} message={found.data.response} />
            {found.data.sources.length > 0 && <p className="muted small">Names from {sourcesText(found.data.sources)}</p>}
          </>
        ) : opened && <Spinner label="Loading" />}
    </details>
  )
}
