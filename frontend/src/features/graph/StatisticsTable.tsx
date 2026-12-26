import { useMemo } from 'react'
import { useShallow } from 'zustand/react/shallow'
import type { Method } from '../../api/types'
import { copyText } from '../../shared/clipboard'
import { download } from '../../shared/download'
import { formatCount, formatValue } from '../../shared/format'
import { Icon, IconButton } from '../../shared/ui'
import { csvText } from '../analysis/busTable'
import { useSorted } from '../analysis/sorting'
import { drawn, useStatistics } from '../workspace/data'
import { Letter } from '../workspace/Letter'
import { useLayout } from '../workspace/shortcuts'
import { lockedIn, useWorkspace } from '../workspace/store'
import { colorOf, isOutside } from '../workspace/style'
import { NUMBERS, numbersOf, type Row, statisticsTable, TITLES } from './statistics'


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

/** What belongs to the statistics in the row of the tabs. */
export function StatisticsTools({ measurementId, filename }: { measurementId: string; filename: string }) {
  const { rows, current } = useRows(measurementId)
  const ready = current && rows.some((r) => r.result)
  const copy = () => copyText(statisticsTable(rows).map((row) => row.map((v) => v ?? '').join('\t')).join('\n'))
    .then((done) => useLayout.setState({ toast: done ? 'Statistics copied. Paste them into a spreadsheet or a document.' : 'The browser did not allow to copy' }))
  return (
    <>
      <MethodSelect />
      <IconButton icon="copy" label="Copy the statistics" disabled={!ready} onClick={copy} />
      <IconButton icon="download" label="Save the statistics as CSV" disabled={!ready} onClick={() => download(new Blob([csvText(statisticsTable(rows))], { type: 'text/csv' }), `${filename.replace(/\.[^.]*$/, '')}_statistics.csv`)} />
    </>
  )
}

/** Statistics between P1 and P2. */
export function StatisticsTable({ measurementId }: { measurementId: string }) {
  const { rows: all, current, two } = useRows(measurementId)
  const selected = useWorkspace((s) => s.selected)
  const { select, setProbeCount } = useWorkspace.getState()
  const { rows, sorting } = useSorted(all, [
    (r) => r.signal.name, (r) => r.signal.unit || null, ...NUMBERS.map((_, i) => (r: Row) => numbersOf(r)[i]!), (r) => r.result?.count ?? null, (r) => r.result?.invalid ?? null,
  ])
  if (!two) return <div className="empty"><p>Minimum, maximum, mean, RMS and standard deviation are calculated between two probes.</p><button type="button" onClick={() => setProbeCount(2)}>Use two probes</button></div>
  if (!all.length) return <p className="empty">Minimum, maximum, mean, RMS and standard deviation between P1 and P2 appear here when a signal is drawn.</p>
  return (
    <div className="table-scroll">
      <table className={`data-table ${current ? '' : 'stale'}`}>
        <thead>
          <tr>
            {TITLES.map((title, i) => {
              const on = sorting.by?.by === i ? sorting.by : null
              return (
                <th key={title} className={i > 1 ? 'right' : ''} aria-sort={on ? (on.down ? 'descending' : 'ascending') : undefined}>
                  <button type="button" className="sort" title={title === 'Std dev' ? 'Standard deviation: how far the samples are from the mean.\nClick to sort' : 'Click to sort'} onClick={() => sorting.click(i)}>{title}{on && <Icon name={on.down ? 'down' : 'up'} size={11} />}</button>
                </th>
              )
            })}
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => {
            const { signal: s, result: v, states } = row
            return (
              <tr key={s.id} className={selected.includes(s.id) ? 'active' : ''} onClick={(e) => select(s.id, e.ctrlKey || e.metaKey)}>
                <td><i className="swatch" style={{ background: colorOf(s) }} /><Letter recording={s.recording} />{s.name}</td>
                <td className="muted">{s.unit}</td>
                {numbersOf(row).map((n, i) => <td key={i} className={`right ${i < 2 && isOutside(s.style, n) ? 'outside' : ''}`}>{(n !== null && states?.[n]) || formatValue(n, 6)}</td>)}
                <td className="right">{v ? formatCount(v.count) : '–'}</td>
                <td className="right">{v?.invalid ? formatCount(v.invalid) : '–'}</td>
              </tr>
            )
          })}
        </tbody>
      </table>
    </div>
  )
}
