import { type KeyboardEvent, type PointerEvent, type ReactNode, useEffect, useRef, useState } from 'react'
import type { AiNumbers, PersonRow, WorkspaceRow } from '../../api/types'
import { formatBytes, formatCount, formatShort } from '../../shared/format'
import { formatMoney, formatRound } from '../../shared/money'
import { formatDay, formatSpeed, type Point, ticks, tokensOf } from './report'

const HEIGHT = 190
const EDGE = { left: 58, right: 14, top: 22, bottom: 24 }

function useWidth() {
  const box = useRef<HTMLDivElement>(null)
  const [width, setWidth] = useState(0)
  useEffect(() => {
    const observer = new ResizeObserver(([entry]) => setWidth(Math.floor(entry!.contentRect.width)))
    observer.observe(box.current!)
    return () => observer.disconnect()
  }, [])
  return [box, width] as const
}

const axisBytes = (n: number) => formatBytes(n).replace('.0 ', ' ')

/** One value for each day, as columns for what happened on that day, or as a line for a state at its end. `speed`: bytes per second, `currency`: amounts of money */
export function DayChart<T>({ points, value, kind, label, about, speed = false, currency }: { points: Point<T>[]; value: (p: Point<T>) => number | null; kind: 'line' | 'columns'; label: string; about: (p: Point<T>) => ReactNode; speed?: boolean; currency?: string }) {
  const [box, width] = useWidth()
  const [at, setAt] = useState<number | null>(null)
  const format = currency ? (v: number) => formatMoney(v, currency) : speed ? formatSpeed : kind === 'line' ? formatBytes : formatCount
  const values = points.map(value)
  const marks = ticks(Math.max(...values.map((v) => v ?? 0)), kind === 'columns' && !currency)
  const [w, h] = [Math.max(width - EDGE.left - EDGE.right, 10), HEIGHT - EDGE.top - EDGE.bottom]
  const slot = w / points.length
  const x = (i: number) => EDGE.left + (i + 0.5) * slot
  const y = (v: number) => EDGE.top + h - (v / marks.at(-1)!) * h
  const known = values.flatMap((v, i) => (v === null ? [] : [{ i, v }]))
  const line = known.map(({ i, v }, k) => `${k ? 'L' : 'M'}${x(i).toFixed(1)} ${y(v).toFixed(1)}`).join('')
  const end = known.at(-1)
  const best = kind === 'columns' ? known.reduce<{ i: number; v: number } | undefined>((a, b) => (b.v > (a?.v ?? 0) ? b : a), undefined) : end
  // Above the line also where it comes from a higher value
  const near = best && kind === 'line' ? known.filter(({ i }) => x(best.i) - x(i) < 55) : best ? [best] : []
  const labelY = y(Math.max(0, ...near.map(({ v }) => v))) - 9
  const every = Math.max(1, Math.ceil(points.length / Math.max(2, Math.floor(w / 80))))
  const bar = Math.min(24, Math.max(slot - 2, 1))

  const hover = (e: PointerEvent) => {
    const left = e.clientX - e.currentTarget.getBoundingClientRect().left - EDGE.left
    setAt(Math.min(points.length - 1, Math.max(0, Math.floor(left / slot))))
  }
  const keys = (e: KeyboardEvent) => {
    const to = { ArrowLeft: (at ?? points.length) - 1, ArrowRight: (at ?? -1) + 1, Home: 0, End: points.length - 1 }[e.key]
    if (e.key === 'Escape') setAt(null)
    if (to === undefined) return
    e.preventDefault()
    setAt(Math.min(points.length - 1, Math.max(0, to)))
  }
  const here = at === null ? null : points[at]
  return (
    <div className="day-chart" ref={box}>
      {width > 0 && (
        <svg width={width} height={HEIGHT} viewBox={`0 0 ${width} ${HEIGHT}`} role="img" aria-label={label} tabIndex={0}
          onPointerMove={hover} onPointerLeave={() => setAt(null)} onBlur={() => setAt(null)} onKeyDown={keys}>
          {marks.map((v) => (
            <g key={v}>
              <line className="grid" x1={EDGE.left} x2={width - EDGE.right} y1={y(v)} y2={y(v)} />
              <text x={EDGE.left - 8} y={y(v) + 4} textAnchor="end">{currency ? formatRound(v, currency) : speed || kind === 'line' ? axisBytes(v) : formatShort(v)}</text>
            </g>
          ))}
          {points.map((p, i) => (points.length - 1 - i) % every === 0 && <text key={p.day} x={x(i)} y={HEIGHT - 6} textAnchor={i === points.length - 1 && slot < 44 ? 'end' : 'middle'}>{formatDay(p.day, false)}</text>)}
          {at !== null && <line className="cross" x1={x(at)} x2={x(at)} y1={EDGE.top} y2={EDGE.top + h} />}
          {kind === 'line' ? (
            <>
              {known.length > 1 && <path className="wash" d={`${line}L${x(end!.i)} ${y(0)}L${x(known[0]!.i)} ${y(0)}Z`} />}
              <path className="line" d={line} />
              {end && <circle className="dot" cx={x(end.i)} cy={y(end.v)} r={4.5} />}
              {at !== null && values[at] != null && <circle className="dot" cx={x(at)} cy={y(values[at])} r={4.5} />}
            </>
          ) : known.map(({ i, v }) => v > 0 && <path key={i} className={`column ${at === i ? 'on' : ''}`} d={column(x(i) - bar / 2, y(v), bar, y(0))} />)}
          {best && at === null && <text className="value" x={Math.min(x(best.i), width - EDGE.right)} y={labelY} textAnchor={x(best.i) > width - 60 ? 'end' : 'middle'}>{format(best.v)}</text>}
        </svg>
      )}
      {here && at !== null && (
        <div className="day-tip" role="status" style={x(at) > width / 2 ? { right: width - x(at) + 10 } : { left: x(at) + 10 }}>
          <b>{values[at] == null ? 'Unknown' : format(values[at])}</b>
          <span>{about(here)}</span>
          <span className="muted">{formatDay(here.day)}</span>
        </div>
      )}
    </div>
  )
}

/** Round at the top only, because it stands on the axis. */
function column(x: number, top: number, width: number, bottom: number) {
  const r = Math.min(4, width / 2, bottom - top)
  return `M${x} ${bottom}V${top + r}Q${x} ${top} ${x + r} ${top}H${x + width - r}Q${x + width} ${top} ${x + width} ${top + r}V${bottom}Z`
}

const Row = ({ w, open, children, end }: { w: WorkspaceRow; open: (w: WorkspaceRow) => void; children: ReactNode; end: string }) => (
  <li>
    <button type="button" onClick={() => open(w)} title={`${w.name} of ${w.owner}\n${w.recordings} recordings, ${formatBytes(w.size_bytes)}`}>
      <span className="name">{w.name} <span className="muted small">{w.owner}</span></span>
      <span className="track">{children}</span>
      <span className="end">{end}</span>
    </button>
  </li>
)

export function SizeBars({ rows, others, othersBytes, open }: { rows: WorkspaceRow[]; others: number; othersBytes: number; open: (w: WorkspaceRow) => void }) {
  const max = Math.max(...rows.map((w) => w.size_bytes), othersBytes)
  const bar = (n: number) => <i className="size" style={{ width: `${(n / max) * 100}%` }} />
  if (!rows.length) return <p className="empty">There are no recordings yet.</p>
  return (
    <ul className="bars">
      {rows.map((w) => <Row key={w.id} w={w} open={open} end={formatBytes(w.size_bytes)}>{bar(w.size_bytes)}</Row>)}
      {others > 0 && <li><div><span className="name">{others} others</span><span className="track">{bar(othersBytes)}</span><span className="end">{formatBytes(othersBytes)}</span></div></li>}
    </ul>
  )
}

export function UploadBars({ rows, open }: { rows: WorkspaceRow[]; open: (w: WorkspaceRow) => void }) {
  if (!rows.length) return <p className="empty">No uploads in this period.</p>
  return (
    <ul className="bars">
      {rows.map((w) => <Row key={w.id} w={w} open={open} end={formatCount(w.uploads)}><i className="size" style={{ width: `${(w.uploads / rows[0]!.uploads) * 100}%` }} /></Row>)}
    </ul>
  )
}

/** Tokens, or questions if the endpoint does not say the tokens */
export function AiBars({ rows }: { rows: ({ person: PersonRow } & AiNumbers)[] }) {
  if (!rows.length) return <p className="empty">No AI requests in this period.</p>
  const tokens = rows.some((x) => tokensOf(x) > 0)
  const of = (x: AiNumbers) => (tokens ? tokensOf(x) : x.questions)
  return (
    <ul className="bars">
      {rows.map((x) => (
        <li key={x.person.id}>
          <div title={`${x.person.username}\n${formatCount(x.questions)} questions, ${formatCount(tokensOf(x))} tokens`}>
            <span className="name">{x.person.name}</span><span className="track"><i className="size" style={{ width: `${(of(x) / of(rows[0]!)) * 100}%` }} /></span><span className="end">{formatShort(of(x))}</span>
          </div>
        </li>
      ))}
    </ul>
  )
}
