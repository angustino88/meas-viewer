import { useQuery } from '@tanstack/react-query'
import { type ReactNode, useMemo, useState } from 'react'
import { api } from '../../api/client'
import type { Diagnostics } from '../../api/types'
import { formatCount, formatSeconds } from '../../shared/format'
import { Empty, Notice, Spinner } from '../../shared/ui'
import { ChosenList } from './ChosenList'
import { Details, Message, WithDetails } from './DiagnosticBytes'
import { DTC_LIST, type DtcColumn, type DtcRow, type Exchange, historyOf, lastText, shortStatus, statusText, sourcesText, useDiagnostics } from './diagnostics'
import { showRange } from './events'
import { useSortedBy } from './listTable'
import { InWindowButton } from '../trace/TraceWindow'
import { showInTrace, wantsWindow } from '../trace/window'

const time = (ns: number) => formatSeconds(Math.round(ns / 1e6) * 1e6, 3)

const SORTED_BY: Record<DtcColumn, (d: DtcRow) => number | string | null> = {
  ecu: (d) => d.ecuText, dtc: (d) => d.text, first: (d) => d.first_status, last: (d) => (d.last.kind === 'read' ? d.last.status : null), changes: (d) => d.changes, cleared: (d) => d.cleared_ns, back: (d) => d.back_ns,
}

const cellsOf = (d: DtcRow, names: string[]): Record<DtcColumn, ReactNode> => ({
  ecu: <span title={d.ecuText}>{d.ecuText}</span>,
  dtc: <span title={`${d.text} ${d.name}`}><b>{d.text}</b> {d.name}</span>,
  first: <span title={statusText(d.first_status, names)}>{shortStatus(d.first_status, names)}</span>,
  last: <span title={lastText(d, names)} className={d.last.kind === 'read' ? '' : 'muted'}>{lastText(d, names, true)}</span>,
  changes: d.changes || '–',
  cleared: d.cleared_ns === null ? '–' : time(d.cleared_ns),
  back: d.back_ns === null ? '–' : <span className="error-text">{time(d.back_ns)}</span>,
})

/** Every trouble code of each ECU, and what has become of it. */
export function DtcList({ measurementId, data, all, rows: chosen, exchanges, picked, pick, open }: {
  measurementId: string; data: Diagnostics; all: DtcRow[]; rows: DtcRow[]; exchanges: Exchange[]; picked: number | null; pick: (index: number | null) => void; open: (row: number) => void
}) {
  const names = data.status_bits
  // The longest name of an ECU gets its place, up to a limit: "CAN 2, 0x18DAF110" fits.
  const fit = useMemo(() => ({ ecu: `${Math.min(Math.max(...all.map((d) => d.ecuText.length)), 20) * 6 + 6}px`, ...(all.some((d) => d.name) ? {} : { dtc: '84px' }) }), [all])
  const { rows, sorting } = useSortedBy(DTC_LIST, chosen, SORTED_BY)
  if (!all.length) return <Empty icon="plug">No response with the status of a DTC was found (service 0x19).</Empty>
  if (!rows.length) return <Empty icon="search">No DTC matches this filter.</Empty>
  const at = rows.findIndex((d) => d.index === picked)
  return (
    <>
      {data.more_dtcs && <Notice tone="warning">This recording has very many DTCs. Only the first {formatCount(all.length)} are in the list.</Notice>}
      <WithDetails open={at >= 0}>
        <ChosenList table={DTC_LIST} fit={fit} label="DTCs" sorting={sorting} count={rows.length} selected={at < 0 ? null : at} pick={(i) => pick(rows[i]!.index)}
          cells={(i) => cellsOf(rows[i]!, names)} />
        {at >= 0 && <History key={picked} measurementId={measurementId} of={rows[at]!} names={names} exchanges={exchanges} open={open} close={() => pick(null)} />}
      </WithDetails>
    </>
  )
}

function History({ measurementId, of, names, exchanges, open, close }: { measurementId: string; of: DtcRow; names: string[]; exchanges: Exchange[]; open: (row: number) => void; close: () => void }) {
  const history = useMemo(() => historyOf(of, names), [of, names])
  const trace = (row: number, inWindow: boolean) => {
    showRange(exchanges[row]!)
    showInTrace(exchanges[row]!.messages, exchanges[row]!.start_ns, inWindow)
  }
  return (
    <Details label="History of the DTC" title={`${of.text} ${of.name}`} about={`${of.ecuText} · 0x${of.number.toString(16).toUpperCase().padStart(6, '0')}`} close={close}>
      <ol className="dtc-history">
        {history.map((e, i) => (
          <li key={i} className={e.kind}>
            <div><b>{time(e.at_ns)} s</b> <button type="button" className="link" onClick={() => open(e.row)}>Message</button> <button type="button" className="link" onClick={(click) => trace(e.row, wantsWindow(click))}>Trace</button><InWindowButton show={() => trace(e.row, true)} /></div>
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
