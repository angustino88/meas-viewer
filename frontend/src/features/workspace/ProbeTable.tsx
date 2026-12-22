import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { api } from '../../api/client'
import type { Method, ProbeValue } from '../../api/types'
import { formatCount, formatSeconds, formatValue } from '../../shared/format'
import { IconButton } from '../../shared/ui'
import { previewValue, useDebounced } from './data'
import { COLORS, useWorkspace } from './store'

const METHODS: Record<Method, string> = {
  previous: 'Last sample',
  nearest: 'Nearest sample',
  linear: 'Linear interpolation',
  exact: 'Exact sample only',
}

export function ProbeTable({ measurementId }: { measurementId: string }) {
  const { signals, panes, probes, dragging, method } = useWorkspace()
  const { setMethod, toggle, remove, setColor } = useWorkspace.getState()
  const [picking, setPicking] = useState<string | null>(null)
  const ids = panes.flatMap((p) => p.signals)
  const settled = useDebounced(probes, 120)
  const enabled = ids.length > 0 && !!settled && !dragging
  const pending = (list?: { status: string }[]) => (list?.some((x) => x.status === 'pending') ? 700 : false)

  const values = useQuery({
    queryKey: ['probes', measurementId, ids, settled, method],
    queryFn: ({ signal }) => api.probes(measurementId, { signal_ids: ids, p1_ns: settled!.p1, p2_ns: settled!.p2, method }, signal),
    enabled, placeholderData: keepPreviousData, staleTime: Infinity,
    refetchInterval: (q) => pending(q.state.data?.signals),
  })
  const stats = useQuery({
    queryKey: ['statistics', measurementId, ids, settled],
    queryFn: ({ signal }) => api.statistics(measurementId, { signal_ids: ids, start_ns: settled!.p1, end_ns: settled!.p2 }, signal),
    enabled, placeholderData: keepPreviousData, staleTime: Infinity,
    refetchInterval: (q) => pending(q.state.data?.signals),
  })
  if (!ids.length || !probes) return <section className="probe-table empty">Values at the probes P1 and P2 appear here.</section>

  // Until the server answers for the current positions, show a marked preview.
  const stale = dragging || settled !== probes || values.isPlaceholderData || !values.data
  const statsStale = dragging || settled !== probes || stats.isPlaceholderData
  const byId = new Map(values.data?.signals.map((r) => [r.id, r]))
  const statsById = new Map(stats.data?.signals.map((r) => [r.id, r]))

  return (
    <section className="probe-table" aria-label="Probe values">
      <table>
        <thead>
          <tr>
            <th className="signal-column">
              <label className="method">Between samples
                <select value={method} onChange={(e) => setMethod(e.target.value as Method)}>
                  {Object.entries(METHODS).map(([key, label]) => <option key={key} value={key}>{label}</option>)}
                </select>
              </label>
            </th>
            <th>Unit</th><th className="right">P1</th><th className="right">P2</th><th className="right">P2 − P1</th>
            <th className="right section">Min</th><th className="right">Max</th><th className="right">Mean</th><th className="right">RMS</th><th className="right">Samples</th>
            <th><span className="sr-only">Actions</span></th>
          </tr>
        </thead>
        <tbody>
          {ids.map((id) => {
            const s = signals[id]!
            const r = byId.get(id)
            const st = statsById.get(id)
            const cell = (name: 'p1' | 'p2') =>
              stale ? <Preview id={id} t={probes[name]} table={s.value_table} /> : r?.status === 'ready' ? <Exact p={r[name]} /> : '–'
            const stat = (key: 'min' | 'max' | 'mean' | 'rms') => (st?.status === 'ready' ? formatValue(st[key], 6) : '–')
            return (
              <tr key={id} className={s.visible ? '' : 'off'}>
                <td className="signal-column">
                  <button type="button" className="swatch-button" aria-label={`Color of ${s.name}`} aria-expanded={picking === id} onClick={() => setPicking(picking === id ? null : id)}>
                    <i className="swatch" style={{ background: `var(--series-${s.color + 1})` }} />
                  </button>
                  {picking === id && (
                    <span className="palette">
                      {Array.from({ length: COLORS }, (_, i) => (
                        <button key={i} type="button" aria-label={`Color ${i + 1}`} onClick={() => { setColor(id, i); setPicking(null) }}>
                          <i className="swatch" style={{ background: `var(--series-${i + 1})` }} />
                        </button>
                      ))}
                    </span>
                  )}
                  <span className="name" title={`${s.group}: ${s.name}`}>{s.name}</span>
                </td>
                <td className="muted">{s.unit}</td>
                <td className="right number">{cell('p1')}</td>
                <td className="right number">{cell('p2')}</td>
                <td className="right number">{!stale && r?.status === 'ready' ? formatValue(r.delta) : '–'}</td>
                <td className={`right number section ${statsStale ? 'stale' : ''}`}>{stat('min')}</td>
                <td className={`right number ${statsStale ? 'stale' : ''}`}>{stat('max')}</td>
                <td className={`right number ${statsStale ? 'stale' : ''}`}>{stat('mean')}</td>
                <td className={`right number ${statsStale ? 'stale' : ''}`}>{stat('rms')}</td>
                <td className={`right number ${statsStale ? 'stale' : ''}`}>
                  {st?.status === 'ready' ? formatCount(st.count) : '–'}
                  {st?.status === 'ready' && st.invalid > 0 && <sup title={`${formatCount(st.invalid)} invalid samples are not included`}> !</sup>}
                </td>
                <td className="actions">
                  <IconButton icon={s.visible ? 'eye' : 'eyeOff'} label={s.visible ? 'Hide' : 'Show'} onClick={() => toggle(id)} />
                  <IconButton icon="close" label={`Remove ${s.name}`} onClick={() => remove(id)} />
                </td>
              </tr>
            )
          })}
        </tbody>
      </table>
    </section>
  )
}

function Preview({ id, t, table }: { id: string; t: number; table: Record<string, string> | null }) {
  const v = previewValue(id, t)
  if (v === undefined || v === null) return <span className="stale">…</span>
  return <span className="stale" title="Preview from the drawn data">≈ {table?.[v] ?? formatValue(Number(v.toPrecision(5)))}</span>
}

const NOTES: Record<ProbeValue['quality'], string | null> = {
  exact: null, held: 'last sample', nearest: 'nearest sample', interpolated: 'interpolated',
  invalid: 'invalid sample', unavailable: 'no data here',
}

function Exact({ p }: { p: ProbeValue }) {
  const note = NOTES[p.quality]
  const title = p.sample_t_ns !== null ? `Sample at ${formatSeconds(p.sample_t_ns)} s` : undefined
  if (p.value === null) return <span className="muted" title={title}>{note}</span>
  return (
    <span title={title}>
      {p.text ? `${p.text} (${formatValue(p.value)})` : formatValue(p.value)}
      {p.quality === 'interpolated' && <sup title="Interpolated between two samples">i</sup>}
    </span>
  )
}
