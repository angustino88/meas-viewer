import { useMemo } from 'react'
import { useShallow } from 'zustand/react/shallow'
import type { Method } from '../../api/types'
import { copyText } from '../../shared/clipboard'
import { download } from '../../shared/download'
import { formatCount, formatDelta, formatValue } from '../../shared/format'
import { Empty, IconButton } from '../../shared/ui'
import { csvText } from '../analysis/busTable'
import { ChosenList, ColumnsButton } from '../analysis/ChosenList'
import { listTable, useSortedBy } from '../analysis/listTable'
import { drawn, useStatistics } from '../workspace/data'
import { Letter } from '../workspace/Letter'
import { useLayout } from '../workspace/shortcuts'
import { lockedIn, useWorkspace } from '../workspace/store'
import { colorOf, isOutside, writeValue } from '../workspace/style'
import { baseOf } from './numbers'
import { NUMBERS, numbersOf, type Row, statisticsTable } from './statistics'


const METHODS: Record<Method, string> = {
  previous: 'Last sample', nearest: 'Nearest sample', linear: 'Linear interpolation', exact: 'Exact samples only',
}

function MethodSelect() {
  const method = useWorkspace((s) => s.method)
  return (
    <label className="inline" title="Which value a probe shows when it stands between two samples">Probe between samples
      <select value={method} onChange={(e) => useWorkspace.getState().setMethod(e.target.value as Method)}>
        {Object.entries(METHODS).map(([key, label]) => <option key={key} value={key}>{label}</option>)}
      </select>
    </label>
  )
}

function useRows(measurementId: string) {
  const { signals, panes, most, two } = useWorkspace(useShallow(({ signals, panes, most, probeCount }) => ({ signals, panes, most, two: probeCount === 2 })))
  const ids = useMemo(() => (two ? panes.flatMap((p) => p.signals).filter((id) => !lockedIn({ panes, most }).has(id)) : []), [two, panes, most])
  const { values, current } = useStatistics(measurementId, ids)
  const rows = ids.map((id): Row => {
    const r = values.get(id)
    return { signal: signals[id]!, result: r?.status === 'ready' ? r : null, states: signals[id]!.value_table ?? drawn.get(id)?.value_table ?? null }
  })
  return { rows, current, two }
}

function StatisticsTools({ measurementId, filename }: { measurementId: string; filename: string }) {
  const { rows, current, two } = useRows(measurementId)
  const length = useWorkspace((s) => (s.probes ? s.probes.p2 - s.probes.p1 : null))
  const ready = current && rows.some((r) => r.result)
  const copy = () => copyText(statisticsTable(rows).map((row) => row.map((v) => v ?? '').join('\t')).join('\n'))
    .then((done) => useLayout.setState({ toast: done ? 'Statistics copied. Paste them into a spreadsheet or a document.' : 'The browser did not allow to copy' }))
  return (
    <div className="xy-tools">
      <span className="tools-about">{two && length !== null && <>From P1 to P2 <b>{formatDelta(length)}</b></>}</span>
      <span className="spacer" />
      <MethodSelect />
      {rows.length > 0 && <ColumnsButton of={STATISTICS} />}
      <IconButton icon="copy" label="Copy the statistics" disabled={!ready} onClick={copy} />
      <IconButton icon="download" label="Save the statistics as CSV" disabled={!ready} onClick={() => download(new Blob([csvText(statisticsTable(rows))], { type: 'text/csv' }), `${filename.replace(/\.[^.]*$/, '')}_statistics.csv`)} />
    </div>
  )
}

const NUMBER = { width: 'minmax(84px, 1fr)', right: true }
const STATISTICS = listTable('statistics', {
  signal: { title: 'Signal', width: 'minmax(170px, 2.4fr)', always: true },
  unit: { title: 'Unit', width: '64px' },
  min: { title: 'Min', ...NUMBER },
  max: { title: 'Max', ...NUMBER },
  mean: { title: 'Mean', ...NUMBER },
  rms: { title: 'RMS', ...NUMBER },
  deviation: { title: 'Std dev', ...NUMBER, hint: 'Standard deviation: how far the samples are from the mean' },
  samples: { title: 'Samples', ...NUMBER },
  invalid: { title: 'Invalid', ...NUMBER },
})
const numbers = <T,>(read: (at: number) => T) => Object.fromEntries(NUMBERS.map((key, i) => [key, read(i)])) as Record<(typeof NUMBERS)[number], T>
const SORTED_BY = {
  signal: (r: Row) => r.signal.name, unit: (r: Row) => r.signal.unit || null, ...numbers((i) => (r: Row) => numbersOf(r)[i]!),
  samples: (r: Row) => r.result?.count ?? null, invalid: (r: Row) => r.result?.invalid ?? null,
}

/** Statistics between P1 and P2. */
export const StatisticsPanel = ({ measurementId, filename }: { measurementId: string; filename: string }) => (
  <div className="statistics">
    <StatisticsTools measurementId={measurementId} filename={filename} />
    <StatisticsTable measurementId={measurementId} />
  </div>
)

function StatisticsTable({ measurementId }: { measurementId: string }) {
  const { rows: all, current, two } = useRows(measurementId)
  const selected = useWorkspace((s) => s.selected)
  const { select, setProbeCount } = useWorkspace.getState()
  const { rows, sorting } = useSortedBy(STATISTICS, all, SORTED_BY)
  if (!two) return <Empty icon="sum" action={<button type="button" onClick={() => setProbeCount(2)}>Use two probes</button>}>Minimum, maximum, mean, RMS and standard deviation are calculated between two probes.</Empty>
  if (!all.length) return <Empty icon="sum">Minimum, maximum, mean, RMS and standard deviation between P1 and P2 appear here when a signal is drawn.</Empty>
  return (
      <ChosenList table={STATISTICS} label="Statistics" count={rows.length} stale={!current} sorting={sorting} selected={(i) => selected.includes(rows[i]!.signal.id)}
        pick={(i, e) => select(rows[i]!.signal.id, e.ctrlKey || e.metaKey)}
        cells={(i) => {
          const { signal: s, result: v, states } = rows[i]!
          const values = numbersOf(rows[i]!)
          const cell = (n: number | null, at: number) => <span className={at < 2 && isOutside(s.style, n) ? 'outside' : ''}>{(n !== null && states?.[n]) || (at < 2 && baseOf(s.style.format) !== 'dec' ? writeValue(n, s.style.format, formatValue(n, 6)) : formatValue(n, 6))}</span>
          return {
            signal: <span title={s.name}><i className="swatch" style={{ background: colorOf(s) }} /><Letter recording={s.recording} />{s.name}</span>, unit: <span className="muted">{s.unit}</span>,
            ...numbers((at) => cell(values[at]!, at)),
            samples: v ? formatCount(v.count) : '–', invalid: v?.invalid ? formatCount(v.invalid) : '–',
          }
        }} />
  )
}
