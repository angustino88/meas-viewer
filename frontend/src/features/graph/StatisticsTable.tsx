import { useShallow } from 'zustand/react/shallow'
import type { Method } from '../../api/types'
import { formatCount, formatValue } from '../../shared/format'
import { useStatistics } from '../workspace/data'
import { Letter } from '../workspace/Letter'
import { useWorkspace } from '../workspace/store'
import { colorOf } from '../workspace/style'

const METHODS: Record<Method, string> = {
  previous: 'Last sample', nearest: 'Nearest sample', linear: 'Linear interpolation', exact: 'Exact samples only',
}

export function MethodSelect() {
  const method = useWorkspace((s) => s.method)
  return (
    <label className="inline" title="Which value a probe shows when it stands between two samples">Probe between samples
      <select value={method} onChange={(e) => useWorkspace.getState().setMethod(e.target.value as Method)}>
        {Object.entries(METHODS).map(([key, label]) => <option key={key} value={key}>{label}</option>)}
      </select>
    </label>
  )
}

/** Statistics between P1 and P2. */
export function StatisticsTable({ measurementId }: { measurementId: string }) {
  const { signals, panes, selected, probeCount } = useWorkspace(useShallow(({ signals, panes, selected, probeCount }) => ({ signals, panes, selected, probeCount })))
  const { select, setProbeCount } = useWorkspace.getState()
  const two = probeCount === 2
  const ids = two ? panes.flatMap((p) => p.signals) : []
  const { values, current } = useStatistics(measurementId, ids)
  if (!two) return <div className="empty"><p>Minimum, maximum, mean and RMS are calculated between two probes.</p><button type="button" onClick={() => setProbeCount(2)}>Use two probes</button></div>
  if (!ids.length) return <p className="empty">Minimum, maximum, mean and RMS between P1 and P2 appear here when a signal is drawn.</p>
  return (
    <div className="table-scroll">
      <table className={`data-table ${current ? '' : 'stale'}`}>
        <thead><tr><th>Signal</th><th>Unit</th><th className="right">Min</th><th className="right">Max</th><th className="right">Mean</th><th className="right">RMS</th><th className="right">Samples</th><th className="right">Invalid</th></tr></thead>
        <tbody>
          {ids.map((id) => {
            const s = signals[id]!
            const r = values.get(id)
            const v = r?.status === 'ready' ? r : null
            return (
              <tr key={id} className={selected.includes(id) ? 'active' : ''} onClick={(e) => select(id, e.ctrlKey || e.metaKey)}>
                <td><i className="swatch" style={{ background: colorOf(s) }} /><Letter recording={s.recording} />{s.name}</td>
                <td className="muted">{s.unit}</td>
                {(['min', 'max', 'mean', 'rms'] as const).map((k) => <td key={k} className="right">{v ? formatValue(v[k], 6) : '–'}</td>)}
                <td className="right">{v ? formatCount(v.count) : '–'}</td>
                <td className="right">{v ? (v.invalid ? formatCount(v.invalid) : '–') : '–'}</td>
              </tr>
            )
          })}
        </tbody>
      </table>
    </div>
  )
}
