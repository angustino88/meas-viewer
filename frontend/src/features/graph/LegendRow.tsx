import { memo, useEffect, useRef } from 'react'
import type { ProbeResult, ProbeValue } from '../../api/types'
import { formatSeconds, formatValue } from '../../shared/format'
import { Icon, IconButton } from '../../shared/ui'
import { previewValue } from '../workspace/data'
import { Letter } from '../workspace/Letter'
import { personStyle } from '../live/Person'
import { personColors } from '../live/people'
import { type Live, points as helps, useLive, usePointers } from '../live/state'
import { type PlottedSignal, type ProbeName, useWorkspace } from '../workspace/store'
import { openStyle } from '../workspace/shortcuts'
import { colorOf, dashOf, isOutline, isOutside, markerPath, writeValue } from '../workspace/style'
import { useHover } from './hover'
import { hasPoints } from './samples'

export const DRAG_TYPE = 'application/x-meas-signals'

/** Puts signals on a drag. A row that is part of the selection takes the whole selection with it. */
export function dragSignals(e: React.DragEvent, id: string, selected: string[]) {
  e.dataTransfer.setData(DRAG_TYPE, JSON.stringify(selected.includes(id) ? selected : [id]))
  e.dataTransfer.effectAllowed = 'move'
}

interface Props { signal: PlottedSignal; locked: boolean; active: boolean; selected: boolean; result?: ProbeResult; current: boolean }

/** Where somebody is. A mark always counts, and a pointer only when it helps. */
const placeOf = (p: Live['people'][number], l: Live, shown: boolean) => p.mark ?? (shown && helps(p, l) ? p.pointer : null)

export const LegendRow = memo(function LegendRow({ signal: s, locked, active, selected, result, current }: Props) {
  const { select, selectTo, setVisible, remove } = useWorkspace.getState()
  const hot = useHover((h) => h.id === s.id)
  const pointers = usePointers((x) => x.shown)
  const pointed = useLive((l) => { // the color of who points at it
    const by = l.people.find((p) => p.client !== l.client && placeOf(p, l, pointers)?.signal === s.id)
    return by && personColors(l.people.map((p) => p.name)).get(by.name)
  })
  const by = useLive((l) => l.people.flatMap((p) => { const at = placeOf(p, l, pointers); return p.client !== l.client && at?.t === null && at.signal === s.id ? [p.name] : [] }).join(', ')) // here, not at the curve
  const row = useRef<HTMLDivElement>(null)
  const points = useWorkspace((w) => w.samples && hasPoints(s, w.selected))
  const probeCount = useWorkspace((w) => w.probeCount)
  const ready = result?.status === 'ready' ? result : null

  // The signal may have been selected in the plot, with a key, or in the search. A lane out of sight comes to the middle.
  useEffect(() => {
    if (!active) return
    const lane = row.current!.closest('.lane')!
    const [own, shown] = [lane.getBoundingClientRect(), lane.parentElement!.getBoundingClientRect()]
    if (own.bottom <= shown.top + 24 || own.top >= shown.bottom - 24) lane.scrollIntoView({ block: 'center' })
    row.current!.scrollIntoView({ block: 'nearest' })
  }, [active])

  return (
    <div ref={row} data-signal={s.id} className={`legend-row ${selected ? 'active' : ''} ${hot ? 'hot' : ''} ${pointed ? 'pointed' : ''} ${s.visible && !locked ? '' : 'off'}`} style={personStyle(pointed)} draggable
      onClick={(e) => (e.shiftKey ? selectTo(s.id) : e.ctrlKey || e.metaKey ? select(s.id, true) : select(active ? null : s.id))}
      onMouseEnter={() => useHover.setState({ at: null, id: s.id })} onMouseLeave={() => useHover.setState({ id: null })}
      title={`${s.name}\n${s.group}\nClick to select, Ctrl or Shift for several\nDouble-click for its properties, drag to another lane`}
      onDoubleClick={() => { select(s.id); openStyle(s.id) }} onContextMenu={(e) => { e.preventDefault(); openStyle(s.id) }}
      onDragStart={(e) => dragSignals(e, s.id, useWorkspace.getState().selected)}>
      {locked ? <span className="locked" role="img" aria-label="Locked" title="Only for people in a team. Remove another signal to see this one"><Icon name="lock" size={14} /></span> : <input type="checkbox" checked={s.visible} aria-label={`Show ${s.name}`} title={s.visible ? 'Untick to hide the signal' : 'Tick to show the signal'}
        onClick={(e) => e.stopPropagation()} onChange={(e) => { setVisible([s.id], e.target.checked); e.target.blur() }} />}
      <button type="button" className="legend-color" aria-label={`Properties of ${s.name}`} title="Color, line, sample points and number format" onClick={(e) => { e.stopPropagation(); openStyle(s.id) }}>
        <Preview signal={s} points={points} />
      </button>
      <span className="legend-name"><Letter recording={s.recording} />{s.name}{s.unit && <small>{s.unit}</small>}</span>
      {probeCount > 0 && !locked && <Value name="p1" s={s} exact={current && ready ? ready.p1 : null} />}
      {probeCount === 2 && !locked && <Value name="p2" s={s} exact={current && ready ? ready.p2 : null} />}
      {probeCount === 2 && !locked && <span className="legend-value">{current && ready ? writeValue(ready.delta, s.style.format, short(ready.delta)) : '–'}</span>}
      {by && <b className="pointed-by">{by}</b>}
      <span className="legend-actions">
        <IconButton icon="close" label={`Remove ${s.name}`} onClick={(e) => { e.stopPropagation(); remove(s.id) }} />
      </span>
    </div>
  )
})

/** The curve as it is drawn: color, line and sample point. */
function Preview({ signal: { color, style }, points }: { signal: PlottedSignal; points: boolean }) {
  const outline = isOutline(style.marker)
  const only = style.connect === 'points'
  return (
    <svg width="26" height="18" viewBox="0 0 26 18" style={{ color: colorOf({ color, style }) }} aria-hidden="true">
      {!only && <path d="M1 9H25" stroke="currentColor" strokeWidth={Math.min(Math.max(style.width + 0.7, 2), 8)} strokeDasharray={dashOf({ ...style, width: 1.4 }).join(' ')} />}
      {(points || only) && <path d={markerPath(style.marker, 4)} transform="translate(13 9)" fill={outline ? 'var(--chrome)' : 'currentColor'} stroke={outline ? 'currentColor' : 'var(--chrome)'} strokeWidth={outline ? 1.6 : 1.2} />}
    </svg>
  )
}

/** Fits the column. The full value is in the tooltip. */
export const short = (v: number | string | null) => formatValue(v, typeof v === 'number' && Math.abs(v) < 1 ? 4 : 6)

export const NOTES: Record<ProbeValue['quality'], string> = {
  exact: 'Exact sample', held: 'Last sample before the probe', nearest: 'Nearest sample', interpolated: 'Interpolated between two samples',
  invalid: 'invalid', unavailable: 'no data',
}

function Value({ name, s, exact }: { name: ProbeName; s: PlottedSignal; exact: ProbeValue | null }) {
  const t = useWorkspace((w) => w.probes?.[name])
  if (exact) {
    if (exact.value === null) return <span className="legend-value muted">{NOTES[exact.quality]}</span>
    const sample = exact.sample_t_ns === null ? '' : `, sample at ${formatSeconds(exact.sample_t_ns)} s`
    return (
      <span className={`legend-value ${isOutside(s.style, exact.value) ? 'outside' : ''}`} title={`${isOutside(s.style, exact.value) ? 'Beyond the limits\n' : ''}${formatValue(exact.value)}${exact.text ? ` = ${exact.text}` : ''}\n${NOTES[exact.quality]}${sample}`}>
        {exact.text ?? writeValue(exact.value, s.style.format, short(exact.value))}
      </span>
    )
  }
  // Until the server answers for this position: a preview from the drawn data.
  const v = t === undefined ? undefined : previewValue(s.id, t)
  if (v === undefined || v === null) return <span className="legend-value muted">…</span>
  const text = s.value_table?.[v] ?? writeValue(v, s.style.format, short(v))
  return <span className={`legend-value muted ${isOutside(s.style, v) ? 'outside' : ''}`} title={text}>≈ {text}</span>
}
