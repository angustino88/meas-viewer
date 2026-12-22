import { memo, useEffect, useRef, useState } from 'react'
import type { ProbeResult, ProbeValue } from '../../api/types'
import { formatSeconds, formatValue } from '../../shared/format'
import { IconButton } from '../../shared/ui'
import { previewValue } from '../workspace/data'
import { COLORS, type PlottedSignal, type ProbeName, useWorkspace } from '../workspace/store'
import { useHover } from './hover'

export const DRAG_TYPE = 'application/x-meas-signal'

interface Props { signal: PlottedSignal; active: boolean; selected: boolean; result?: ProbeResult; current: boolean }

export const LegendRow = memo(function LegendRow({ signal: s, active, selected, result, current }: Props) {
  const { select, selectTo, toggle, remove, setColor } = useWorkspace.getState()
  const [picking, setPicking] = useState(false)
  const hot = useHover((h) => h.id === s.id)
  const row = useRef<HTMLDivElement>(null)
  const color = `var(--series-${s.color + 1})`
  const ready = result?.status === 'ready' ? result : null

  // The signal may have been selected in the plot or with a key.
  useEffect(() => { if (active) row.current!.scrollIntoView({ block: 'nearest' }) }, [active])

  return (
    <div ref={row} className={`legend-row ${selected ? 'active' : ''} ${hot ? 'hot' : ''} ${s.visible ? '' : 'off'}`} draggable
      onClick={(e) => (e.shiftKey ? selectTo(s.id) : e.ctrlKey || e.metaKey ? select(s.id, true) : select(active ? null : s.id))}
      onMouseEnter={() => useHover.setState({ at: null, id: s.id })} onMouseLeave={() => useHover.setState({ id: null })}
      title={`${s.name}\n${s.group}\nClick to select, Ctrl or Shift for several, drag to another lane`}
      onDragStart={(e) => { e.dataTransfer.setData(DRAG_TYPE, s.id); e.dataTransfer.effectAllowed = 'move' }}>
      <button type="button" className="legend-color" aria-label={`Color of ${s.name}`} aria-expanded={picking} onClick={(e) => { e.stopPropagation(); setPicking(!picking) }}>
        <i className={s.dashed ? 'dashed' : ''} style={{ color }} />
      </button>
      {picking && (
        <span className="palette" onClick={(e) => e.stopPropagation()}>
          {Array.from({ length: COLORS }, (_, i) => (
            <button key={i} type="button" aria-label={`Color ${i + 1}`} onClick={() => { setColor(s.id, i); setPicking(false) }}>
              <i style={{ background: `var(--series-${i + 1})` }} />
            </button>
          ))}
        </span>
      )}
      <span className="legend-name">{s.name}{s.unit && <small>{s.unit}</small>}</span>
      <Value name="p1" s={s} exact={current && ready ? ready.p1 : null} />
      <Value name="p2" s={s} exact={current && ready ? ready.p2 : null} />
      <span className="legend-value">{current && ready ? short(ready.delta) : '–'}</span>
      <span className="legend-actions">
        <IconButton icon={s.visible ? 'eye' : 'eyeOff'} label={s.visible ? `Hide ${s.name}` : `Show ${s.name}`} onClick={(e) => { e.stopPropagation(); toggle(s.id) }} />
        <IconButton icon="close" label={`Remove ${s.name}`} onClick={(e) => { e.stopPropagation(); remove(s.id) }} />
      </span>
    </div>
  )
})

/** Fits the column. The full value is in the tooltip. */
const short = (v: number | string | null) => formatValue(v, typeof v === 'number' && Math.abs(v) < 1 ? 4 : 6)

const NOTES: Record<ProbeValue['quality'], string> = {
  exact: 'Exact sample', held: 'Last sample before the probe', nearest: 'Nearest sample', interpolated: 'Interpolated between two samples',
  invalid: 'invalid', unavailable: 'no data',
}

function Value({ name, s, exact }: { name: ProbeName; s: PlottedSignal; exact: ProbeValue | null }) {
  const t = useWorkspace((w) => w.probes?.[name])
  if (exact) {
    if (exact.value === null) return <span className="legend-value muted">{NOTES[exact.quality]}</span>
    const sample = exact.sample_t_ns === null ? '' : `, sample at ${formatSeconds(exact.sample_t_ns)} s`
    return (
      <span className="legend-value" title={`${formatValue(exact.value)}${exact.text ? ` = ${exact.text}` : ''}\n${NOTES[exact.quality]}${sample}`}>
        {exact.text ?? short(exact.value)}
      </span>
    )
  }
  // Until the server answers for this position: a preview from the drawn data.
  const v = t === undefined ? undefined : previewValue(s.id, t)
  if (v === undefined || v === null) return <span className="legend-value muted">…</span>
  return <span className="legend-value muted">≈ {s.value_table?.[v] ?? short(v)}</span>
}
