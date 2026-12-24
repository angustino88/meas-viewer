import { type PointerEvent, useEffect, useMemo, useRef, useState } from 'react'
import { BRAKING, curve, LENGTH, type Moment, momentAt } from './drive'

const REST = BRAKING.start + 1 // s, where P1 comes to a stop
const RUN = 2600 // ms from the start of the drive to there
const AXIS = 26 // px
const CAR = 84
const LABEL = 34 // px at the top of a lane, so that no curve runs through its name
const PER_METRE = 2.6 // px between car and truck. Not the scale of the cars, or the truck would never be seen.

const LANES: { name: string; unit: string; color: number; top: number; share: number; steps?: boolean; read: (m: Moment) => number }[] = [
  { name: 'VehicleSpeed', unit: 'km/h', color: 1, top: 101, share: 0.44, read: (m) => m.speed },
  { name: 'EngineSpeed', unit: 'rpm', color: 2, top: 2900, share: 0.34, read: (m) => m.rpm },
  { name: 'Gear', unit: '', color: 3, top: 5, share: 0.22, steps: true, read: (m) => m.gear },
]

/** What this tool does, over a whole drive: its signals, and the car at P1. The pointer moves P1, as in the graph. */
export function DrivePicture() {
  const box = useRef<HTMLDivElement>(null)
  const [{ width, height }, setSize] = useState({ width: 0, height: 0 })
  const [t, setT] = useState(REST)
  const moved = useRef(false)

  useEffect(() => {
    const observer = new ResizeObserver(([entry]) => setSize({ width: entry!.contentRect.width, height: entry!.contentRect.height }))
    observer.observe(box.current!)
    return () => observer.disconnect()
  }, [])
  useEffect(() => {
    if (matchMedia('(prefers-reduced-motion: reduce)').matches) return
    let frame = 0
    let begin = 0
    const step = (now: number) => {
      begin ||= now
      const part = Math.min((now - begin) / RUN, 1)
      if (moved.current) return
      setT(REST * (1 - (1 - part) ** 3))
      if (part < 1) frame = requestAnimationFrame(step)
    }
    frame = requestAnimationFrame(step)
    return () => cancelAnimationFrame(frame)
  }, [])

  function point(e: PointerEvent) {
    moved.current = true
    const { left } = box.current!.getBoundingClientRect()
    setT(Math.min(Math.max(((e.clientX - left) / width) * LENGTH, 0), LENGTH))
  }
  return (
    <div className="drive" ref={box} aria-hidden="true" onPointerMove={point} onPointerDown={point}>
      {width > 0 && height > 0 && <Picture width={width} height={height} t={t} />}
    </div>
  )
}

function Picture({ width, height, t }: { width: number; height: number; t: number }) {
  const road = Math.min(Math.max(height * 0.24, 92), 210)
  const x = (time: number) => (time / LENGTH) * width
  const lanes = useMemo(() => {
    let top = road
    return LANES.map((lane) => {
      const size = (height - road - AXIS) * lane.share
      const place = { ...lane, from: top, to: top + size }
      const line = curve(lane.read, x, (v) => place.to - 8 - (v / lane.top) * (size - 8 - LABEL), lane.steps)
      top += size
      return { ...place, line }
    })
  }, [width, height])
  const now = momentAt(t)
  const [p1, p2] = [x(t), x(BRAKING.end)]
  const bottom = height - AXIS
  const [left, right] = [Math.min(p1, p2), Math.max(p1, p2)]
  const between = `${Math.abs(BRAKING.end - t).toFixed(3)} s`
  const every = width < 500 ? 20 : 10
  return (
    <svg width={width} height={height}>
      <Road width={width} height={road} x={p1} now={now} />
      {Array.from({ length: Math.floor((LENGTH - 1) / every) }, (_, i) => (i + 1) * every).map((s) => (
        <g key={s}>
          <path className="grid" d={`M${x(s)} ${road}V${bottom}`} />
          <text className="time" x={x(s)} y={height - 8} textAnchor="middle">{s} s</text>
        </g>
      ))}
      <rect className="between" x={left} y={road} width={right - left} height={bottom - road} />
      {lanes.map(({ name, color, to, line }) => (
        <g key={name} style={{ '--curve': `var(--series-${color})` } as React.CSSProperties}>
          <path className="area" d={`${line}V${to}H0Z`} />
          <path className="curve" d={line} />
          <path className="lane-end" d={`M0 ${to}H${width}`} />
        </g>
      ))}
      <path className="probe p2" d={`M${p2} ${road}V${bottom}`} />
      <path className="probe" d={`M${p1} ${road}V${bottom}`} />
      {lanes.map(({ name, color, from, to, top, read }) => <circle key={name} r="4.5" cx={p1} cy={to - 8 - (read(now) / top) * (to - from - 8 - LABEL)} fill={`var(--series-${color})`} className="dot" />)}
      {lanes.map(({ name, unit, color, from, read }) => (
        <text key={name} className="name" x="16" y={from + 24}>{name}<tspan className="number" dx="8" fill={`var(--series-${color}-text)`}>{Math.round(read(now))} {unit}</tspan></text>
      ))}
      {right - left > 96 && (
        <g className="length">
          <path d={`M${left} ${bottom - 14}H${right}M${left + 7} ${bottom - 18}L${left} ${bottom - 14}L${left + 7} ${bottom - 10}M${right - 7} ${bottom - 18}L${right} ${bottom - 14}L${right - 7} ${bottom - 10}`} />
          <text x={(left + right) / 2} y={bottom - 9} textAnchor="middle">{between}</text>
        </g>
      )}
      <Flag name="P2" x={p2} y={road - 20} width={width} />
      <Flag name="P1" x={p1} y={road - 20} width={width} />
    </svg>
  )
}

const Flag = ({ name, x, y, width }: { name: string; x: number; y: number; width: number }) => (
  <g className={`flag-${name.toLowerCase()}`} transform={`translate(${x > width - 30 ? x - 28 : x} ${y})`}><rect width="28" height="20" /><text x="14" y="15" textAnchor="middle">{name}</text></g>
)

/** From above. The car is at P1, and the marks on the road pass by as fast as it drives. */
function Road({ width, height, x, now }: { width: number; height: number; x: number; now: Moment }) {
  const middle = height / 2
  const edge = Math.max(height * 0.13, 12)
  const lane = middle - edge
  const y = middle + lane / 2 // drives on the right
  const scale = Math.min(lane / 62, 1.2)
  return (
    <g className="road">
      <defs>
        <radialGradient id="brake-glow"><stop offset="0" stopColor="#ff3b30" stopOpacity=".75" /><stop offset="1" stopColor="#ff3b30" stopOpacity="0" /></radialGradient>
        <linearGradient id="beam"><stop offset="0" stopColor="#fff" stopOpacity=".22" /><stop offset="1" stopColor="#fff" stopOpacity="0" /></linearGradient>
      </defs>
      <rect className="verge" width={width} height={height} />
      <rect className="asphalt" y={edge} width={width} height={height - 2 * edge} />
      <path className="border" d={`M0 ${edge + 5}H${width}M0 ${height - edge - 5}H${width}`} />
      <path className="marks" d={`M0 ${middle}H${width}`} strokeDashoffset={(now.way * 9) % 72} />
      <g transform={`translate(${x + now.gap * PER_METRE} ${y}) scale(${scale})`}><Truck /></g>
      <g transform={`translate(${x} ${y}) scale(${scale})`}>
        <path d="M-6 -13L150 -34V34L-6 13Z" fill="url(#beam)" />
        {now.braking && <ellipse cx={-CAR - 6} rx="34" ry="28" fill="url(#brake-glow)" />}
        <Car braking={now.braking} />
      </g>
    </g>
  )
}

/** Its front is at 0, so that P1 is where the car is. */
const Car = ({ braking }: { braking: boolean }) => (
  <g transform={`translate(${-CAR} 0)`}>
    <rect className="shadow" x="3" y="-14" width={CAR - 2} height="37" rx="13" />
    <path className="glass" d="M53 -18l5 -6h4l-2 7zM53 18l5 6h4l-2 -7z" />
    <path className="body" d="M10 -18.500C24 -20 58 -20 70 -17.500C80 -15 84 -9 84 0S80 15 70 17.500C58 20 24 20 10 18.500C3 17.500 0 12 0 0S3 -17.500 10 -18.500Z" />
    <path className="glass" d="M50 -14.500C57 -13.500 62 -12.500 64 -11.500Q67 0 64 11.500C62 12.500 57 13.500 50 14.500Q54 0 50 -14.500ZM15 -13Q11 0 15 13L22 11.500Q19.500 0 22 -11.500ZM22 -16.200L47 -16.700L44 -14.200L25 -13.600ZM22 16.200L47 16.700L44 14.200L25 13.600Z" />
    <path className="crease" d="M69 -11Q77 -9 81 -7M69 11Q77 9 81 7" />
    <path className="lamp" d="M75 -15.200Q80 -13 82 -8L78 -9.500ZM75 15.200Q80 13 82 8L78 9.500Z" />
    <path className={braking ? 'stop on' : 'stop'} d="M1.500 -14.500Q4 -17 8 -17.500L5 -10L.8 -9ZM1.500 14.500Q4 17 8 17.500L5 10L.8 9Z" />
  </g>
)

/** Its rear is at 0. */
const Truck = () => (
  <g>
    <rect className="shadow" x="4" y="-18" width="192" height="46" rx="5" />
    <rect className="glass" x="146" y="-15" width="12" height="30" />
    <rect className="trailer" y="-22" width="150" height="44" rx="2.500" />
    <path className="rib" d="M25 -22V22M50 -22V22M75 -22V22M100 -22V22M125 -22V22" />
    <path className="stop" d="M0 -20H3V-12H0ZM0 20H3V12H0Z" />
    <path className="trailer" d="M156 -20H184Q194 -19 194 -10V10Q194 19 184 20H156Z" />
    <path className="glass" d="M182 -17Q190 -16 190.500 -9V9Q190 16 182 17Q185 0 182 -17Z" />
  </g>
)
