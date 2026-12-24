import { memo, type PointerEvent, useEffect, useMemo, useRef, useState } from 'react'
import { BRAKING, curve, framesAt, LENGTH, type Moment, momentAt, phases } from './drive'

const REST = 23.6 // s, where P1 comes to a stop
const RUN = 3000 // ms from the start of the drive to there
const AXIS = 24 // px, with the times
const STATE = 22 // px of each state
const ROW = 21 // px of each frame
const LABEL = 28 // px at the top of a lane, so that no curve runs through the names
const CAR = 84
const PER_METRE = 4 // px between car and truck. Not the scale of the cars, or the truck would never be seen.

interface Curve { name: string; unit: string; color: number; low: number; high: number; digits: number; read: (m: Moment) => number }
const signal = (name: string, unit: string, color: number, low: number, high: number, digits: number, read: Curve['read']): Curve => ({ name, unit, color, low, high, digits, read })
/** The axis is that of the first curve, which is also the one in front. */
const LANES: { share: number; ticks: number[]; curves: Curve[] }[] = [
  { share: 0.4, ticks: [0, 30, 60, 90, 120], curves: [
    signal('VehicleSpeed', 'km/h', 1, 0, 120, 1, (m) => m.speed), signal('WheelSpeedFL', 'km/h', 5, 0, 120, 1, (m) => m.left), signal('WheelSpeedFR', 'km/h', 4, 0, 120, 1, (m) => m.right)] },
  { share: 0.32, ticks: [0, 1000, 2000, 3000], curves: [
    signal('EngineSpeed', 'rpm', 2, 0, 3000, 0, (m) => m.rpm), signal('EngineTorque', 'Nm', 7, -60, 330, 0, (m) => m.torque)] },
  { share: 0.28, ticks: [-6, -3, 0, 3], curves: [
    signal('LongAccel', 'm/s²', 3, -7.5, 4.8, 2, (m) => m.accel), signal('BrakePressure', 'bar', 8, 0, 130, 1, (m) => m.pressure)] },
]
const STATES: { name: string; color: number; read: (m: Moment) => string | null }[] = [
  { name: 'Gear', color: 6, read: (m) => `D${m.gear}` },
  { name: 'Brake', color: 8, read: (m) => (m.braking ? 'Pressed' : null) },
  { name: 'ABS', color: 4, read: (m) => (m.abs ? 'Active' : null) },
]
const [[speed, ...wheels], [rpm], [accel, pressure]] = LANES.map((lane) => lane.curves) as [[Curve, ...Curve[]], Curve[], Curve[]]
const DECODED = [[rpm!, LANES[1]!.curves[1]!], [speed, accel!], [wheels[0]!, pressure!]] // of the frames, in their order
const PHASES = STATES.map((s) => phases(s.read))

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
    const gutter = gutterOf(width)
    setT(Math.min(Math.max(((e.clientX - left - gutter) / (width - gutter)) * LENGTH, 0), LENGTH))
  }
  return (
    <div className="drive" ref={box} aria-hidden="true" onPointerMove={point} onPointerDown={point}>
      {width > 0 && height > 0 && <Picture width={width} height={height} t={t} />}
    </div>
  )
}

const gutterOf = (width: number) => (width < 500 ? 38 : 52)

function Picture({ width, height, t }: { width: number; height: number; t: number }) {
  const gutter = gutterOf(width)
  const small = width < 500 || height < 520
  const road = Math.min(Math.max(height * 0.2, 84), 170)
  const x = (time: number) => gutter + (time / LENGTH) * (width - gutter)
  const frames = small || height < 620 ? [] : framesAt(t)
  const trace = height - (frames.length ? frames.length * ROW + 12 : 0) // where the frames begin
  const bottom = trace - AXIS
  const states = bottom - STATES.length * STATE - 6
  const lanes = useMemo(() => {
    let from = road
    return LANES.map((lane) => {
      const to = from + (states - road) * lane.share
      const place = { ...lane, from, to }
      from = to
      return place
    })
  }, [road, states])
  const now = momentAt(t)
  const [p1, p2] = [x(t), x(BRAKING.end)]
  const [left, right] = [Math.min(p1, p2), Math.max(p1, p2)]
  return (
    <svg width={width} height={height}>
      <Road width={width} height={road} x={p1} now={now} />
      <Curves lanes={lanes} width={width} gutter={gutter} states={states} bottom={bottom} />
      <rect className="between" x={left} y={road} width={right - left} height={bottom - road} />
      <path className="probe p2" d={`M${p2} ${road}V${bottom}`} />
      <path className="probe" d={`M${p1} ${road}V${bottom}`} />
      {lanes.map((lane) => lane.curves.map((c) => <circle key={c.name} r="3.5" cx={p1} cy={heightOf(c, lane)(c.read(now))} fill={`var(--series-${c.color})`} className="dot" />))}
      {lanes.map(({ from, curves }) => (
        <text key={from} className="name" x={gutter + 10} y={from + 19}>
          {curves.slice(0, small ? 1 : 3).map((c, i) => (
            <tspan key={c.name} dx={i ? 18 : 0}>{c.name} <tspan className="number" fill={`var(--series-${c.color}-text)`}>{c.read(now).toFixed(c.digits)} {c.unit}</tspan></tspan>
          ))}
        </text>
      ))}
      {right - left > 90 && (
        <g className="length">
          <path d={`M${left} ${states - 14}H${right}M${left + 7} ${states - 18}L${left} ${states - 14}L${left + 7} ${states - 10}M${right - 7} ${states - 18}L${right} ${states - 14}L${right - 7} ${states - 10}`} />
          <text x={(left + right) / 2} y={states - 9} textAnchor="middle">{Math.abs(BRAKING.end - t).toFixed(3)} s</text>
        </g>
      )}
      <Flag name="P2" x={p2} y={road - 20} width={width} />
      <Flag name="P1" x={p1} y={road - 20} width={width} />
      {!!frames.length && <path className="trace" d={`M0 ${trace}H${width}V${height}H0Z`} />}
      {frames.map(({ id, name, bytes }, i) => (
        <text key={id} className="frame" y={trace + 20 + i * ROW}>
          <tspan x="14">{(t - (t % 0.01) + (i + 1) * 0.00023).toFixed(6)}</tspan>
          <tspan x="104">CAN 1</tspan><tspan x="160">{id}</tspan><tspan x="204" className="message">{name}</tspan>
          {bytes.map((b, k) => <tspan key={k} x={324 + k * 26} className={b.changed ? 'changed' : ''}>{b.hex}</tspan>)}
          {width > 800 && <tspan x="556">{DECODED[i]!.map((c) => `${c.name} ${c.read(now).toFixed(c.digits)}`).join('  ')}</tspan>}
        </text>
      ))}
    </svg>
  )
}

interface Place { from: number; to: number }
const heightOf = ({ low, high }: Curve, { from, to }: Place) => (v: number) => to - 5 - ((v - low) / (high - low)) * (to - from - 5 - LABEL)

/** Everything that stays when P1 moves. */
const Curves = memo(function Curves({ lanes, width, gutter, states, bottom }: { lanes: (Place & (typeof LANES)[number])[]; width: number; gutter: number; states: number; bottom: number }) {
  const x = (time: number) => gutter + (time / LENGTH) * (width - gutter)
  const top = lanes[0]!.from
  const major = width < 500 ? 10 : 5
  const times = Array.from({ length: LENGTH - 1 }, (_, i) => i + 1)
  return (
    <>
      <path className="grid fine" d={times.filter((s) => s % major).map((s) => `M${x(s)} ${top}V${bottom}`).join('')} />
      <path className="grid" d={times.filter((s) => !(s % major)).map((s) => `M${x(s)} ${top}V${bottom}`).join('')} />
      <path className="tick" d={times.map((s) => `M${x(s)} ${bottom}v${s % major ? 3 : 6}`).join('')} />
      {times.filter((s) => !(s % major)).map((s) => <text key={s} className="time" x={x(s)} y={bottom + 18} textAnchor="middle">{s} s</text>)}
      {lanes.map((lane) => {
        const main = lane.curves[0]!
        const y = heightOf(main, lane)
        const shown = lane.ticks.filter((_, i) => lane.to - lane.from > 95 || !(i % 2))
        return (
          <g key={main.name}>
            <linearGradient id={`under-${main.name}`} gradientUnits="userSpaceOnUse" x1="0" x2="0" y1={lane.from} y2={lane.to}>
              <stop offset="0" stopColor={`var(--series-${main.color})`} stopOpacity=".3" /><stop offset="1" stopColor={`var(--series-${main.color})`} stopOpacity="0" />
            </linearGradient>
            <path className="grid" d={shown.map((v) => `M${gutter} ${y(v)}H${width}`).join('')} />
            <path className="tick" style={{ stroke: `var(--series-${main.color})` }} d={`M${gutter} ${y(lane.ticks.at(-1)!)}V${y(lane.ticks[0]!)}${shown.map((v) => `M${gutter - 5} ${y(v)}h5`).join('')}`} />
            {shown.map((v) => <text key={v} className="scale" x={gutter - 8} y={y(v) + 4} textAnchor="end" fill={`var(--series-${main.color}-text)`}>{v}</text>)}
            <path d={`${curve(main.read, x, y)}V${y(Math.max(main.low, 0))}H${gutter}Z`} fill={`url(#under-${main.name})`} />
            {[...lane.curves].reverse().map((c) => {
              const line = curve(c.read, x, heightOf(c, lane))
              return <g key={c.name} className="curve" stroke={`var(--series-${c.color})`}>{c === main && <path className="glow" d={line} />}<path className={c === main ? 'main' : ''} d={line} /></g>
            })}
            <path className="lane-end" d={`M0 ${lane.to}H${width}`} />
          </g>
        )
      })}
      {STATES.map(({ name, color }, i) => {
        const y = states + 5 + i * STATE
        return (
          <g key={name}>
            <text className="scale" x={gutter - 8} y={y + 13} textAnchor="end">{name}</text>
            <path className="lane-end" d={`M${gutter} ${y + 9}H${width}`} />
            {PHASES[i]!.filter((p) => p.value !== null).map((p) => {
              const size = x(p.to) - x(p.from) - 1
              return (
                <g key={p.from}>
                  <rect className="state" x={x(p.from)} y={y} width={size} height={STATE - 4} rx="2" fill={`var(--series-${color})`} stroke={`var(--series-${color})`} />
                  {size > p.value!.length * 7 + 4 && <text className="scale" x={x(p.from) + size / 2} y={y + 13} textAnchor="middle">{p.value}</text>}
                </g>
              )
            })}
          </g>
        )
      })}
      <path className="lane-end" d={`M0 ${bottom}H${width}`} />
    </>
  )
})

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
