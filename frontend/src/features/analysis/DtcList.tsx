import { useQuery } from '@tanstack/react-query'
import { type MouseEvent, type ReactNode, useMemo, useState } from 'react'
import { api } from '../../api/client'
import type { Diagnostics } from '../../api/types'
import { formatCount, formatSeconds } from '../../shared/format'
import { Notice, Spinner } from '../../shared/ui'
import { Details, Message, WithDetails } from './DiagnosticBytes'
import { type DtcColumn, dtcColumns, type DtcRow, type Exchange, historyOf, lastText, shortStatus, statusText, sourcesText, useDiagnostics } from './diagnostics'
import { showRange } from './events'
import { type Column, RowList } from './RowList'
import { useSorted } from './sorting'
import { useResized } from './widths'
import { useLayout } from '../workspace/shortcuts'

const time = (ns: number) => formatSeconds(Math.round(ns / 1e6) * 1e6, 3)

/** The longest name of an ECU gets its place, up to a limit: "CAN 2, 0x18DAF110" fits. */
const columnsFor = (rows: DtcRow[]): Record<DtcColumn, Column> => ({
  ecu: { title: 'ECU', width: `${Math.min(Math.max(...rows.map((d) => d.ecuText.length)), 20) * 6 + 6}px`, hint: 'CAN identifier of the ECU that has the DTC. On Ethernet its address' },
  dtc: { title: 'DTC', width: rows.some((d) => d.name) ? 'minmax(100px, 2fr)' : '84px' },
  first: { title: 'First status', width: 'minmax(110px, 1.5fr)', hint: 'When the DTC was read for the first time' },
  last: { title: 'Last status', width: 'minmax(110px, 1.5fr)', hint: 'What the recording says at its end' },
  changes: { title: 'Changes', width: '56px', right: true, hint: 'How often the status was another one than before' },
  cleared: { title: 'Cleared (s)', width: '76px', right: true, hint: 'The last time that the ECU has cleared the DTC' },
  back: { title: 'Back (s)', width: '64px', right: true, hint: 'When it had a fault again after that' },
})

const SORTED_BY: Record<DtcColumn, (d: DtcRow) => number | string | null> = {
  ecu: (d) => d.ecuText, dtc: (d) => d.text, first: (d) => d.first_status, last: (d) => (d.last.kind === 'read' ? d.last.status : null), changes: (d) => d.changes, cleared: (d) => d.cleared_ns, back: (d) => d.back_ns,
}

function cellOf(d: DtcRow, key: DtcColumn, names: string[]): ReactNode {
  switch (key) {
    case 'ecu': return <span title={d.ecuText}>{d.ecuText}</span>
    case 'dtc': return <span title={`${d.text} ${d.name}`}><b>{d.text}</b> {d.name}</span>
    case 'first': return <span title={statusText(d.first_status, names)}>{shortStatus(d.first_status, names)}</span>
    case 'last': return <span title={lastText(d, names)} className={d.last.kind === 'read' ? '' : 'muted'}>{lastText(d, names, true)}</span>
    case 'changes': return d.changes || '–'
    case 'cleared': return d.cleared_ns === null ? '–' : time(d.cleared_ns)
    case 'back': return d.back_ns === null ? '–' : <span className="error-text">{time(d.back_ns)}</span>
  }
}

/** Every trouble code of each ECU, and what has become of it. */
export function DtcList({ measurementId, data, all, rows: chosen, exchanges, open, onHeadMenu }: {
  measurementId: string; data: Diagnostics; all: DtcRow[]; rows: DtcRow[]; exchanges: Exchange[]; open: (row: number) => void; onHeadMenu: (e: MouseEvent) => void
}) {
  const [picked, setPicked] = useState<number | null>(null)
  const names = data.status_bits
  const keys = dtcColumns.use((s) => s.shown)
  const { columns, resizing } = useResized('dtcs', keys, useMemo(() => { const of = columnsFor(all); return keys.map((key) => of[key]) }, [all, keys]))
  const { rows, sorting } = useSorted(chosen, keys.map((key) => SORTED_BY[key]), keys)
  if (!all.length) return <p className="empty">No response with the status of a DTC was found (service 0x19).</p>
  if (!rows.length) return <p className="empty">No DTC matches this filter.</p>
  const at = rows.findIndex((d) => d.index === picked)
  return (
    <>
      {data.more_dtcs && <Notice tone="warning">This recording has very many DTCs. Only the first {formatCount(all.length)} are in the list.</Notice>}
      <WithDetails open={at >= 0}>
        <RowList label="DTCs" columns={columns} wide resizing={resizing} onHeadMenu={onHeadMenu} sorting={sorting} count={rows.length} selected={at < 0 ? null : at} pick={(i) => setPicked(rows[i]!.index)}
          cells={(i) => keys.map((key) => cellOf(rows[i]!, key, names))} />
        {at >= 0 && <History key={picked} measurementId={measurementId} of={rows[at]!} names={names} exchanges={exchanges} open={open} close={() => setPicked(null)} />}
      </WithDetails>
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
